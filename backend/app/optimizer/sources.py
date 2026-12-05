"""The one seam between P2-B's planning code and Person 1's modules.

Everything the options / compare code needs from the data and governance layers
goes through these three functions, so the adapter is the only place to change
when Person 1's function names land. Nothing here opens schools.sqlite.

If Person 1's module is not available, these raise DataUnavailable: callers must
surface the error (HTTP 503), never substitute fixtures.
"""

from __future__ import annotations

from typing import Optional

from app.contracts import BuildingProfile, OverrideProposal, PLANNING_STATUS
from app.optimizer.options import CostOptionRow
from app.optimizer.portfolio_service import ServiceUnavailable


class DataUnavailable(ServiceUnavailable):
    """Person 1's module is missing or failed. Subclass of P2-A's ServiceUnavailable so
    every planning route maps it to 503."""


def _num(x) -> Optional[float]:
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def planning_profiles() -> list[BuildingProfile]:
    """Full profiles (with systems) for the occupied schools only."""
    try:
        from app.data import list_planning_profiles  # type: ignore[attr-defined]
    except ImportError as e:
        raise DataUnavailable(f"Person 1 data module not available: {e}") from e
    profiles = list(list_planning_profiles())
    bad = [p.building_id for p in profiles if p.status != PLANNING_STATUS]
    if bad:
        raise DataUnavailable(f"non-planning buildings returned by data module: {bad[:5]}")
    return profiles


def cost_option_rows() -> list[CostOptionRow]:
    try:
        from app.data import get_cost_options  # type: ignore[attr-defined]
    except ImportError as e:
        raise DataUnavailable(f"Person 1 data module not available: {e}") from e
    out = []
    for r in get_cost_options():
        g = r.get if isinstance(r, dict) else (lambda k, _r=r: getattr(_r, k, None))
        out.append(
            CostOptionRow(
                building_id=g("building_id"),
                option=g("option"),
                cost_low_usd=_num(g("cost_low_usd")),
                cost_high_usd=_num(g("cost_high_usd")),
            )
        )
    return out


def snapshot_overrides(snapshot_id: str) -> list[OverrideProposal]:
    """Accepted overrides that a snapshot carries. The raw snapshot has none."""
    try:
        from app.governance import accepted_overrides  # type: ignore[attr-defined]
    except ImportError as e:
        raise DataUnavailable(f"Person 1 governance module not available: {e}") from e
    return list(accepted_overrides(snapshot_id))

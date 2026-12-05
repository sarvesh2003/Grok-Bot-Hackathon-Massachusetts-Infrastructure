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


class UnknownSnapshot(KeyError, ValueError):
    """No such PlanningSnapshot. KeyError for our 404s, ValueError so /api/portfolio gives 422."""

    def __str__(self) -> str:
        return f"unknown snapshot: {self.args[0]}"


def _num(x) -> Optional[float]:
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _data():
    """Person 1's data package, or DataUnavailable."""
    try:
        import app.data as data
    except ImportError as e:
        raise DataUnavailable(f"Person 1 data module not available: {e}") from e
    return data


def _call(fn, *a):
    """Call a Person 1 data function; its DataUnavailableError (no schools.sqlite) -> ours."""
    err = getattr(_data(), "DataUnavailableError", None)
    try:
        return fn(*a)
    except Exception as e:
        if err is not None and isinstance(e, err):
            raise DataUnavailable(str(e)) from e
        raise


def planning_profiles() -> list[BuildingProfile]:
    """Full profiles (with systems) for the occupied schools only."""
    data = _data()
    profiles = list(_call(data.list_planning_profiles))
    bad = [p.building_id for p in profiles if p.status != PLANNING_STATUS]
    if bad:
        raise DataUnavailable(f"non-planning buildings returned by data module: {bad[:5]}")
    return profiles


def cost_option_rows() -> list[CostOptionRow]:
    data = _data()
    out = []
    for r in _call(data.get_cost_options):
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


#: Shown on every option (cost_basis) and comparison note while governance is missing.
NO_GOVERNANCE_NOTE = (
    "OVERRIDES NOT APPLIED: governance module (lane 1) not available, so snapshot "
    "{snapshot_id} is treated as having no accepted overrides"
)


def _accepted_overrides_fn():
    try:
        from app.governance import accepted_overrides  # type: ignore[attr-defined]
    except ImportError:
        return None
    return accepted_overrides


def overrides_note(snapshot_id: str) -> Optional[str]:
    """None when the snapshot's overrides were resolved; a label when they could not be."""
    if _accepted_overrides_fn() is None:
        return NO_GOVERNANCE_NOTE.format(snapshot_id=snapshot_id)
    return None


def snapshot_overrides(snapshot_id: str) -> list[OverrideProposal]:
    """Accepted overrides that a snapshot carries. Without the governance module the
    snapshot has none, and overrides_note() says so (callers must surface it)."""
    fn = _accepted_overrides_fn()
    if fn is None:
        return []
    try:
        return list(fn(snapshot_id))
    except KeyError as e:
        raise UnknownSnapshot(snapshot_id) from e

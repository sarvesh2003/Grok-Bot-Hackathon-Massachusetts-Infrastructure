"""Override proposals made by the agent.

The agent can only *propose*. Status is always `proposed` here; nothing in this
module (or anything the agent can reach) sets accepted / rejected / deferred.
Acceptance happens only through POST /api/overrides/{id}/review from the UI.
"""

from __future__ import annotations

import threading
import uuid
from typing import Optional

from app.contracts import CostLine, OverrideProposal, ReviewStatus

_STORE: dict[str, OverrideProposal] = {}
_LOCK = threading.Lock()


class ProposalError(ValueError):
    pass


def propose(
    *,
    building_id: str,
    system: str,
    field: str,
    reason: str,
    uncertainty: str,
    evidence_ids: list[str],
    original: Optional[str] = None,
    proposed: Optional[str] = None,
    proposed_condition: Optional[int] = None,
    proposed_cost_line: Optional[str] = None,
) -> OverrideProposal:
    if not evidence_ids:
        raise ProposalError("evidence_ids must cite at least one EvidenceRecord")
    if not reason.strip() or not uncertainty.strip():
        raise ProposalError("reason and uncertainty are required")
    if proposed_condition is None and proposed_cost_line is None and proposed is None:
        raise ProposalError("give proposed, proposed_condition or proposed_cost_line")
    p = OverrideProposal(
        id=f"ovr-agent-{uuid.uuid4().hex[:10]}",
        building_id=building_id,
        system=system,
        field=field,
        original=original,
        proposed=proposed,
        proposed_condition=proposed_condition,
        proposed_cost_line=CostLine(proposed_cost_line) if proposed_cost_line else None,
        evidence_ids=list(evidence_ids),
        reason=reason.strip(),
        uncertainty=uncertainty.strip(),
        status=ReviewStatus.PROPOSED,  # always; see module docstring
    )
    with _LOCK:
        _STORE[p.id] = p
    return p


def list_proposals(building_id: Optional[str] = None) -> list[OverrideProposal]:
    with _LOCK:
        items = list(_STORE.values())
    return [p for p in items if building_id is None or p.building_id == building_id]


def clear() -> None:
    with _LOCK:
        _STORE.clear()

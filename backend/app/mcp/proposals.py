"""Override proposals made by the agent.

The agent can only *propose*. Proposals are persisted through governance
(`app.governance.register_proposal(actor="agent")`), which accepts only status
proposed/escalated, so they appear in the staff review queue. Acceptance happens
only through POST /api/overrides/{id}/review from the UI; governance refuses
reviews by non-human actors.
"""

from __future__ import annotations

import threading
import uuid
from typing import Optional

from app.contracts import CostLine, OverrideProposal, ReviewStatus
from app.governance import overrides as gov

_AGENT_IDS: list[str] = []      # ids this process's agent registered, in order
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
    stored = gov.register_proposal(p, actor="agent")
    with _LOCK:
        _AGENT_IDS.append(stored.id)
    return stored


def list_proposals(building_id: Optional[str] = None) -> list[OverrideProposal]:
    """Agent-made proposals with their *current* governance status (staff may have reviewed them)."""
    with _LOCK:
        ids = list(_AGENT_IDS)
    out = []
    for oid in ids:
        try:
            p = gov.get_override(oid)
        except KeyError:
            continue
        if building_id is None or p.building_id == building_id:
            out.append(p)
    return out


def clear() -> None:
    """Forget this process's agent ids (tests). Governance records are append-only and stay."""
    with _LOCK:
        _AGENT_IDS.clear()

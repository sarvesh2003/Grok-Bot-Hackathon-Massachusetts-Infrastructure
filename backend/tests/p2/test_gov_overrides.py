"""Governance (lane 1 #27, built by P2-B): proposals, human review, snapshots, audit."""

import json
import sqlite3
from pathlib import Path

import pytest

from app.contracts import OverrideProposal, ReviewStatus
from app import governance as gov

FIX = Path(__file__).resolve().parents[3] / "fixtures"


@pytest.fixture(autouse=True)
def app_db(tmp_path, monkeypatch):
    path = tmp_path / "app.sqlite"
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(path))
    return path


@pytest.fixture
def proposal():
    return OverrideProposal(**json.loads((FIX / "override_proposal_techboston.json").read_text()))


def test_raw_snapshot_seeded_and_has_no_overrides():
    assert [s.id for s in gov.list_snapshots()] == ["snap-raw"]
    assert gov.accepted_overrides("snap-raw") == []
    with pytest.raises(KeyError):
        gov.accepted_overrides("snap-nope")


def test_register_never_accepts(proposal):
    for bad in (ReviewStatus.ACCEPTED, ReviewStatus.REJECTED, ReviewStatus.DEFERRED):
        with pytest.raises(ValueError):
            gov.register_proposal(proposal.model_copy(update={"status": bad}))
    with pytest.raises(ValueError):
        gov.register_proposal(proposal.model_copy(update={"reviewer": "Someone"}))
    p = gov.register_proposal(proposal, actor="agent")
    assert p.status == ReviewStatus.PROPOSED and p.reviewer is None
    assert gov.get_override(proposal.id) == p
    ev = gov.list_audit(proposal.id)
    assert [(e.actor, e.action) for e in ev] == [("agent", "override.proposed")]


def test_register_idempotent_but_not_overwriting(proposal):
    gov.register_proposal(proposal)
    gov.register_proposal(proposal)
    assert len(gov.list_proposals()) == 1 and len(gov.list_audit(proposal.id)) == 1
    with pytest.raises(ValueError):
        gov.register_proposal(proposal.model_copy(update={"reason": "different"}))


def test_escalated_registration(proposal):
    p = gov.register_proposal(proposal.model_copy(update={"id": "ovr-bla-roof", "status": ReviewStatus.ESCALATED}))
    assert p.status == ReviewStatus.ESCALATED and p.reviewer is None
    assert [x.id for x in gov.list_proposals(status=ReviewStatus.ESCALATED)] == ["ovr-bla-roof"]


@pytest.mark.parametrize("reviewer,reason", [("agent", "ok"), ("Grok", "ok"), ("", "ok"), ("Dana Lee", ""), ("Dana Lee", "  ")])
def test_review_needs_human_and_reason(proposal, reviewer, reason):
    gov.register_proposal(proposal)
    with pytest.raises(ValueError):
        gov.review_override(proposal.id, ReviewStatus.ACCEPTED, reviewer, reason)
    assert gov.get_override(proposal.id).status == ReviewStatus.PROPOSED


def test_review_outcomes_and_finality(proposal):
    gov.register_proposal(proposal)
    with pytest.raises(ValueError):
        gov.review_override(proposal.id, ReviewStatus.ESCALATED, "Dana Lee", "x")
    d = gov.review_override(proposal.id, ReviewStatus.DEFERRED, "Dana Lee", "need inspection first")
    assert d.status == ReviewStatus.DEFERRED and d.reviewer == "Dana Lee" and d.reviewed_at is not None
    a = gov.review_override(proposal.id, ReviewStatus.ACCEPTED, "Dana Lee", "inspection confirms outages")
    assert a.status == ReviewStatus.ACCEPTED and a.review_reason == "inspection confirms outages"
    with pytest.raises(gov.ReviewConflict):
        gov.review_override(proposal.id, ReviewStatus.REJECTED, "Sam Ortiz", "changed my mind")
    actions = [e.action for e in gov.list_audit(proposal.id)]
    assert actions == ["override.accept", "override.defer", "override.proposed"]
    with pytest.raises(KeyError):
        gov.review_override("nope", ReviewStatus.ACCEPTED, "Dana Lee", "x")


def test_snapshot_captures_accepted_and_is_frozen(proposal):
    gov.register_proposal(proposal)
    other = proposal.model_copy(update={"id": "ovr-other", "system": "Roof"})
    gov.register_proposal(other)
    s0 = gov.create_snapshot("snap-raw")
    assert s0.accepted_override_ids == [] and s0.parent_id == "snap-raw"
    gov.review_override(proposal.id, ReviewStatus.ACCEPTED, "Dana Lee", "outages")
    gov.review_override(other.id, ReviewStatus.REJECTED, "Dana Lee", "no evidence")
    s1 = gov.create_snapshot(s0.id, note="after review")
    assert s1.accepted_override_ids == [proposal.id] and s1.parent_id == s0.id
    acc = gov.accepted_overrides(s1.id)
    assert [o.id for o in acc] == [proposal.id] and acc[0].status == ReviewStatus.ACCEPTED
    assert gov.accepted_overrides(s0.id) == []  # earlier snapshot unchanged
    assert [s.id for s in gov.list_snapshots()] == ["snap-raw", s0.id, s1.id]
    assert gov.list_audit(s1.id)[0].action == "snapshot.create"
    with pytest.raises(KeyError):
        gov.create_snapshot("snap-missing")


def test_store_is_append_only(proposal, app_db):
    gov.register_proposal(proposal)
    gov.review_override(proposal.id, ReviewStatus.DEFERRED, "Dana Lee", "wait")
    gov.review_override(proposal.id, ReviewStatus.ACCEPTED, "Dana Lee", "ok")
    conn = sqlite3.connect(app_db)
    assert conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM proposals").fetchone()[0] == 1
    assert "schools" not in str(app_db)


def test_planning_sources_use_governance(proposal):
    """P2 planning picks up a snapshot's accepted overrides through governance, unlabeled."""
    from app.optimizer import sources

    gov.register_proposal(proposal)
    gov.review_override(proposal.id, ReviewStatus.ACCEPTED, "Dana Lee", "outages")
    s = gov.create_snapshot()
    assert [o.id for o in sources.snapshot_overrides(s.id)] == [proposal.id]
    assert sources.overrides_note(s.id) is None
    with pytest.raises(sources.UnknownSnapshot):
        sources.snapshot_overrides("snap-missing")


def test_only_one_accepted_override_per_system(proposal):
    agent = proposal.model_copy(update={"id": "ovr-agent-1", "proposed_condition": 4, "proposed": "4"})
    gov.register_proposal(proposal, actor="system")
    gov.register_proposal(agent, actor="agent")
    gov.review_override(agent.id, ReviewStatus.ACCEPTED, "Dana Lee", "agent case is stronger")
    with pytest.raises(gov.ReviewConflict, match="ovr-agent-1"):
        gov.review_override(proposal.id, ReviewStatus.ACCEPTED, "Dana Lee", "also this one")
    assert gov.get_override(proposal.id).status == ReviewStatus.PROPOSED
    # rejecting or deferring the duplicate is still allowed
    assert gov.review_override(proposal.id, ReviewStatus.REJECTED, "Dana Lee", "duplicate of ovr-agent-1").status == ReviewStatus.REJECTED
    other_system = proposal.model_copy(update={"id": "ovr-roof", "system": "Roof"})
    gov.register_proposal(other_system)
    assert gov.review_override(other_system.id, ReviewStatus.ACCEPTED, "Dana Lee", "ok").status == ReviewStatus.ACCEPTED
    assert [o.id for o in gov.accepted_overrides(gov.create_snapshot().id)] == ["ovr-agent-1", "ovr-roof"]


def test_agent_style_condition_4_repair_option_line_delta():
    """OPTION LEVEL ONLY: condition 2 -> 4 + replacement line changes TechBoston's repair option by
    +3,904,000. At PLAN level the solver drops TechBoston at 900M (see test_p2b_realdata)."""
    from app.contracts import BuildingProfile, CostLine
    from app.optimizer.options import build_repair_option

    tb = next(BuildingProfile(**p) for p in json.loads((FIX / "building_profiles.json").read_text()) if p["building_id"] == "BPS-124")
    base = OverrideProposal(**json.loads((FIX / "override_accepted_techboston.json").read_text()))
    o = base.model_copy(update={"proposed_condition": 4, "proposed": "4"})
    raw, rev = build_repair_option(tb), build_repair_option(tb, [o])
    line = next(l for l in rev.lines if l.system == o.system)
    assert line.in_scope and line.cost_line == CostLine.REPLACEMENT and line.condition == 4
    assert sum(l.cost_usd for l in rev.lines) - sum(l.cost_usd for l in raw.lines) == 3_904_000

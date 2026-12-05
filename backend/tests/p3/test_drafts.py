"""Drafts (P3-B): family answer + committee brief, grounding, abstention, routes."""

import asyncio
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent.drafts import DraftRequest, draft, relevant_systems
from app.agent.model import ChatResult, ModelNotConfigured
from app.data import data_dir

HAS_DATA = (Path(data_dir()) / "schools.sqlite").exists()
needs_data = pytest.mark.skipif(not HAS_DATA, reason="organizers' Grokathon data is not present")


def _quincy_id() -> str:
    from app.data import list_public_concerns

    return next(c.id for c in list_public_concerns() if c.building_id == "BPS-123")


class EchoClient:
    """Fake model: copies the first fact lines verbatim with their citations (grounded)."""

    provider, model, configured = "fake", "echo", True

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None, **kw):
        self.calls += 1
        facts = re.findall(r"^- (.*?) evidence: (.*)$", messages[1]["content"], re.M)
        lines = [f"{s} [{ids}]" for s, ids in facts if ids != "(none)"][:3]
        return ChatResult(content="\n".join(lines) + "\nAI-assisted, staff-reviewed.", tool_calls=[],
                          finish_reason="stop", model=self.model, call_id="c", latency_ms=1)


class HallucinatingClient(EchoClient):
    def chat(self, messages, tools=None, **kw):
        self.calls += 1
        return ChatResult(content="We will replace the boiler for $4.2M by 2027 [ev-invented].", tool_calls=[],
                          finish_reason="stop", model=self.model, call_id="c", latency_ms=1)


class Unconfigured(EchoClient):
    configured = False


def test_concern_routing_words() -> None:
    assert "Boiler / heating plant" in relevant_systems("the boiler must be broken; classrooms cold")
    assert "Cooling" in relevant_systems("classrooms above 85F during the June heat wave")
    assert "Boiler / heating plant" not in relevant_systems("classrooms above 85F during the June heat wave")
    assert relevant_systems("Will the district publish building condition data?") == []


@needs_data
def test_quincy_family_template_states_the_evidence() -> None:
    r = asyncio.run(draft(DraftRequest(kind="family", concern_id=_quincy_id(), mode="manual")))
    assert r.status == "draft" and r.mode == "manual" and not r.abstained
    assert r.numbers_checked and r.grounding.ungrounded_numbers == []
    t = r.text
    assert "rated 2 of 5 (Good)" in t                  # boiler
    assert "rated 4 of 5 (Poor)" in t and "Steam traps failing" in t
    assert "rated 5 of 5 (Critical)" in t               # controls
    assert "53 work orders" in t and "boiler running normally" in t
    assert "30 work orders" in t                        # lockouts are not hidden
    assert "5 facilities subcommittee meetings" in t
    assert "staff-reviewed" in t
    assert {c.source_type.value for c in r.citations} >= {"system_table", "consultant_pdf", "work_order", "minutes_pdf"}


@needs_data
def test_quincy_committee_template_is_grounded() -> None:
    r = asyncio.run(draft(DraftRequest(kind="committee", concern_id=_quincy_id(), mode="manual")))
    assert r.numbers_checked, r.grounding
    assert "Systems rated Poor or Critical for this concern" in r.text


@needs_data
def test_model_draft_used_when_grounded() -> None:
    client = EchoClient()
    r = asyncio.run(draft(DraftRequest(kind="family", concern_id=_quincy_id()), client=client))
    assert r.mode == "grok_api" and r.numbers_checked and client.calls == 1
    assert r.disclaimer == "AI-assisted, staff-reviewed."


@needs_data
def test_hallucinated_model_draft_is_rejected_for_template() -> None:
    client = HallucinatingClient()
    r = asyncio.run(draft(DraftRequest(kind="family", concern_id=_quincy_id()), client=client))
    assert client.calls == 2                      # one retry with feedback
    assert r.mode == "manual" and "grounding check" in r.note
    assert "$4.2M" not in r.text and r.numbers_checked


@needs_data
def test_grok_api_mode_without_key_fails_loudly() -> None:
    with pytest.raises(ModelNotConfigured):
        asyncio.run(draft(DraftRequest(kind="family", concern_id=_quincy_id(), mode="grok_api"), client=Unconfigured()))


@needs_data
def test_abstains_for_district_wide_concern_and_eligibility() -> None:
    from app.data import list_public_concerns

    wide = next(c for c in list_public_concerns() if c.building_id is None)
    r = asyncio.run(draft(DraftRequest(kind="family", concern_id=wide.id, mode="manual")))
    assert r.abstained and r.text is None and r.abstain_reason
    r = asyncio.run(draft(DraftRequest(kind="family", building_id="BPS-123", mode="manual",
                                       question="Is my child eligible for a transfer because the classroom is cold?")))
    assert r.abstained and "staff" in r.abstain_reason
    r = asyncio.run(draft(DraftRequest(kind="family", building_id="BPS-123", mode="manual",
                                       question="Please translate the boiler answer into Spanish")))
    assert r.abstained


@needs_data
def test_routes() -> None:
    from app.agent.routes_drafts import router

    app = FastAPI()
    app.include_router(router, prefix="/api")
    c = TestClient(app)
    r = c.post("/api/agent/draft", json={"kind": "committee", "concern_id": _quincy_id(), "mode": "manual"})
    assert r.status_code == 200 and r.json()["numbers_checked"] is True
    assert c.post("/api/agent/draft", json={"kind": "family", "concern_id": "pc-nope", "mode": "manual"}).status_code == 404
    assert c.post("/api/agent/draft", json={"kind": "poem", "mode": "manual"}).status_code == 422

"""Agent loop tests with a scripted model: no network, no Grok credits.

Runs against whatever the backend serves: live data when GROKATHON_DATA is set,
otherwise the MOCK-marked fixtures. The scripted model reads ids from the tool
results it receives, like a real model would.
"""

import asyncio
import json

import pytest

from app.agent import runs
from app.agent.loop import InvestigateRequest, investigate
from app.agent.model import ChatResult, ModelError, ToolCall
from app.mcp import proposals


class Script:
    """A fake ModelClient. `steps` is a list of callables(messages) -> ChatResult."""

    provider, model, configured = "fake", "scripted", True

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = 0
        self.tools_offered = []

    def chat(self, messages, tools=None, **kw):
        self.calls += 1
        self.tools_offered.append(bool(tools))
        if not self.steps:
            raise AssertionError("model called more times than scripted")
        return self.steps.pop(0)(messages)


def tool(name, **args):
    return lambda msgs: ChatResult(content=None, tool_calls=[ToolCall(id=f"t-{name}", name=name, arguments=args)],
                                   finish_reason="tool_calls", model="scripted", call_id="c", latency_ms=1)


def say(text_fn):
    return lambda msgs: ChatResult(content=text_fn(msgs), tool_calls=[], finish_reason="stop",
                                   model="scripted", call_id="c", latency_ms=1)


def last_tool_json(msgs):
    content = [m for m in msgs if m["role"] == "tool"][-1]["content"]
    return json.loads(content.split("\n[note:")[0])


def evidence_ids(msgs):
    return [r["id"] for r in last_tool_json(msgs)["data"]]


def propose_from_evidence(msgs):
    ids = evidence_ids(msgs)
    return ChatResult(content=None, tool_calls=[ToolCall(id="t-p", name="propose_override", arguments={
        "building_id": "BPS-124", "system": "Boiler / heating plant", "field": "condition", "original": "2",
        "proposed_condition": 5, "proposed_cost_line": "replacement", "evidence_ids": ids[:2],
        "reason": "Rated Good but repeated boiler-failure tickets.",
        "uncertainty": "Tickets are a signal, not an engineering rating; staff must confirm."})],
        finish_reason="tool_calls", model="scripted", call_id="c", latency_ms=1)


def grounded_answer(msgs):
    # Quote values straight from the earlier evidence tool result.
    ev = [json.loads(m["content"].split("\n[note:")[0]) for m in msgs if m["role"] == "tool"][0]["data"]
    first = ev[0]
    return f"The record shows value {first['value']} [{first['id']}]. A proposal is pending staff review."


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))
    monkeypatch.setenv("MCP_DATA_MODE", "auto")
    proposals.clear()


def run(req, model, **kw):
    return asyncio.run(investigate(req, model, **kw))


def test_full_investigation_proposes_with_citations_and_grounds_answer():
    m = Script([tool("get_evidence", building_id="BPS-124", system="Boiler"),
                propose_from_evidence, say(grounded_answer)])
    r = run(InvestigateRequest(question="Why does TechBoston keep losing heat?", building_id="BPS-124"), m)
    assert r.mode == "grok_api" and r.status == "done", r.error
    assert len(r.proposals) == 1 and r.proposals[0].status.value == "proposed"
    assert r.proposals[0].evidence_ids and all(e in {f.id for f in r.findings} for e in r.proposals[0].evidence_ids)
    assert r.grounding and r.grounding.grounded, r.grounding
    steps = runs.get_run(r.run_id).steps
    assert [s.tool for s in steps] == ["get_evidence", "propose_override"]
    assert r.model_calls == 3 and r.tool_calls == 2


def test_proposal_citing_unfetched_evidence_is_refused():
    bad = tool("propose_override", building_id="BPS-124", system="Boiler / heating plant", field="condition",
               proposed_condition=5, evidence_ids=["ev-invented"], reason="x", uncertainty="y")
    m = Script([bad, say(lambda msgs: "No supported proposal.")])
    r = run(InvestigateRequest(question="q", building_id="BPS-124"), m)
    assert r.proposals == []
    assert proposals.list_proposals() == []
    step = runs.get_run(r.run_id).steps[0]
    assert not step.ok and "must cite evidence ids returned by tools" in step.output_summary


def test_ungrounded_number_in_answer_is_flagged():
    m = Script([tool("get_evidence", building_id="BPS-124", system="Boiler"),
                say(lambda msgs: "There were about 9999 failures.")])
    r = run(InvestigateRequest(question="q", building_id="BPS-124"), m)
    assert r.grounding and not r.grounding.grounded and "9999" in r.grounding.ungrounded_numbers


def test_model_error_mid_run_keeps_steps_and_reports_error():
    def boom(msgs):
        raise ModelError("HTTP 503: upstream busy")
    m = Script([tool("get_evidence", building_id="BPS-124", system="Boiler"), boom])
    r = run(InvestigateRequest(question="q", building_id="BPS-124"), m)
    assert r.status == "error" and "503" in r.error
    assert len(runs.get_run(r.run_id).steps) == 1 and r.answer is None


def test_model_call_limit_forces_final_answer_without_tools():
    m = Script([tool("get_building_profile", building_id="BPS-124"),
                tool("get_evidence", building_id="BPS-124"),
                say(lambda msgs: "Finding written at the limit.")])
    r = run(InvestigateRequest(question="q", building_id="BPS-124"), m, max_model_calls=3)
    assert m.tools_offered == [True, True, False]
    assert r.status == "done" and r.answer == "Finding written at the limit."


def test_repeated_identical_tool_call_is_not_re_executed():
    m = Script([tool("get_evidence", building_id="BPS-124", system="Boiler"),
                tool("get_evidence", building_id="BPS-124", system="Boiler"),
                say(lambda msgs: "done")])
    r = run(InvestigateRequest(question="q", building_id="BPS-124"), m)
    assert r.tool_calls == 1


def test_manual_mode_runs_deterministic_path_without_model():
    m = Script([])
    r = run(InvestigateRequest(question="q", building_id="BPS-124", mode="manual"), m)
    assert r.mode == "manual" and m.calls == 0
    assert r.findings and r.answer is None


def test_unconfigured_model_falls_back_to_manual_and_says_so():
    m = Script([])
    m.configured = False
    r = run(InvestigateRequest(question="q", building_id="BPS-124"), m)
    assert r.mode == "manual" and "Deterministic path" in r.note

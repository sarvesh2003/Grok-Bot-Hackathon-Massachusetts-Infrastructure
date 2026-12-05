"""Grok agent team with a scripted model: no network, no Grok credits."""

import asyncio
import json
import threading

from app.agent.model import ChatResult, ModelError, ToolCall
from app.agent.orchestrator import OrchestrateRequest, run_to_end


def _say(text):
    return ChatResult(content=text, tool_calls=[], finish_reason="stop", model="scripted", call_id="c", latency_ms=1)


def _tool(name, **args):
    return ChatResult(content=None, tool_calls=[ToolCall(id=f"t-{name}", name=name, arguments=args)],
                      finish_reason="tool_calls", model="scripted", call_id="c", latency_ms=1)


class TeamScript:
    """Answers by role (read from the system prompt). Thread-safe: specialists call it in parallel."""

    provider, model, configured = "fake", "scripted", True

    def __init__(self, fail_planner=False, bad_plan=False):
        self.lock = threading.Lock()
        self.calls = []
        self.fail_planner = fail_planner
        self.bad_plan = bad_plan

    def chat(self, messages, tools=None, **kw):
        system = messages[0]["content"]
        with self.lock:
            self.calls.append((system[:40], bool(tools)))
        used_tool = any(m["role"] == "tool" for m in messages)
        if system.startswith("You are the Lead Grok coordinating"):
            if self.bad_plan:
                return _say("I think we should look at the boiler.")
            return _say(json.dumps({"plan": "Check TechBoston's boiler sources, voices and plan.",
                                    "building_id": "BPS-124",
                                    "tasks": {"evidence": "Compare boiler sources", "community": None,
                                              "planner": "Is BPS-124 funded?"}}))
        if system.startswith("You are the Lead Grok. Your specialists"):
            return _say("**Finding:** sources disagree on the boiler. **Staff decision needed:** review the correction.")
        if "Capital Planner" in system and self.fail_planner:
            raise ModelError("scripted outage")
        if not used_tool and tools:
            if "Evidence Investigator" in system:
                return _tool("find_conflicts", building_id="BPS-124")
            return _tool("list_snapshots")
        return _say("Finding: see the tool output; nothing computed here.")


def test_team_plans_runs_in_parallel_and_briefs():
    o = asyncio.run(run_to_end(OrchestrateRequest(question="Is TechBoston's boiler really Good?"), TeamScript()))
    lanes = {l.key: l for l in o.lanes}
    assert o.status == "done" and o.mode == "grok_api"
    assert o.building_id == "BPS-124"
    assert lanes["community"].status == "skipped"
    assert lanes["evidence"].status == "done" and lanes["evidence"].steps[0].tool == "find_conflicts"
    assert lanes["planner"].status == "done" and lanes["planner"].steps[0].tool == "list_snapshots"
    assert lanes["lead"].steps[0].tool == "list_buildings"
    assert o.briefing and o.grounding is not None
    assert lanes["auditor"].status == "done" and "Checked" in lanes["auditor"].answer


def test_specialist_failure_is_reported_not_hidden():
    o = asyncio.run(run_to_end(OrchestrateRequest(question="TechBoston boiler?"), TeamScript(fail_planner=True)))
    lanes = {l.key: l for l in o.lanes}
    assert o.status == "done"
    assert lanes["planner"].status == "error" and "scripted outage" in lanes["planner"].error
    assert lanes["evidence"].status == "done" and o.briefing


def test_bad_lead_json_falls_back_to_fixed_plan():
    o = asyncio.run(run_to_end(OrchestrateRequest(question="Boiler?", building_id="BPS-124"), TeamScript(bad_plan=True)))
    assert "fixed plan" in (o.plan or "")
    assert all(l.status != "skipped" for l in o.lanes)


def test_manual_mode_runs_tools_without_a_model():
    o = asyncio.run(run_to_end(OrchestrateRequest(question="Boiler?", building_id="BPS-124", mode="manual"), TeamScript()))
    lanes = {l.key: l for l in o.lanes}
    assert o.mode == "manual" and o.briefing is None and "not configured" in o.note
    assert [s.tool for s in lanes["evidence"].steps] == ["get_evidence", "find_conflicts"]


def test_no_agent_can_propose_or_approve():
    from app.agent.orchestrator import SPECIALISTS
    for spec in SPECIALISTS.values():
        assert "propose_override" not in spec["tools"]

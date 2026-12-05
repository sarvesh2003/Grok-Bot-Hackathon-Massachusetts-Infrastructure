"""MCP server tests over the real FastAPI app (in-process)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.mcp import proposals
from app.mcp.tools import TOOLS_BY_NAME

TOKEN = "test-mcp-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    monkeypatch.setenv("MCP_DATA_MODE", "auto")
    monkeypatch.setenv("MCP_REQUEST_LOG", "")
    from app.mcp import guard
    guard.REQUESTS.reset()
    guard.AUTH_FAILURES.reset()
    proposals.clear()


@pytest.fixture
def client():
    return TestClient(app)


def rpc(client, method, params=None, id_=1, headers=None):
    body = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/api/mcp", json=body, headers={**AUTH, **(headers or {})})


def call(client, name, args=None):
    r = rpc(client, "tools/call", {"name": name, "arguments": args or {}})
    assert r.status_code == 200
    res = r.json()["result"]
    text = res["content"][0]["text"]
    return res["isError"], (json.loads(text) if not res["isError"] else text)


# --- auth ---------------------------------------------------------------------

def test_rejects_missing_and_wrong_token(client):
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert client.post("/api/mcp", json=body).status_code == 401
    assert client.post("/api/mcp", json=body, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_fails_closed_without_configured_token(client, monkeypatch):
    monkeypatch.delenv("MCP_TOKEN")
    r = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=AUTH)
    assert r.status_code == 503


# --- protocol -------------------------------------------------------------------

def test_initialize_issues_session_and_instructions(client):
    r = rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "grok", "version": "1"}})
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["protocolVersion"] == "2025-06-18"
    assert "tools" in res["capabilities"]
    assert "Never compute" in res["instructions"]
    assert r.headers["mcp-session-id"].startswith("mcp-")


def test_unknown_protocol_version_gets_server_default(client):
    r = rpc(client, "initialize", {"protocolVersion": "1999-01-01"})
    assert r.json()["result"]["protocolVersion"] == "2025-06-18"


def test_notification_returns_202(client):
    r = client.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=AUTH)
    assert r.status_code == 202 and r.content == b""


def test_parse_error_and_unknown_method(client):
    r = client.post("/api/mcp", content=b"{not json", headers={**AUTH, "content-type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700
    assert rpc(client, "resources/list").json()["error"]["code"] == -32601


def test_get_is_405(client):
    assert client.get("/api/mcp", headers=AUTH).status_code == 405


def test_tools_list_has_no_approval_tools(client):
    tools = rpc(client, "tools/list").json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert "propose_override" in names and "get_building_profile" in names
    for bad in ("review", "approve", "accept", "decision", "snapshot_create"):
        assert not any(bad in n for n in names), names
    for t in tools:
        assert t["inputSchema"]["type"] == "object"


def test_batch(client):
    r = client.post("/api/mcp", headers=AUTH, json=[
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ])
    assert [m["id"] for m in r.json()] == [1, 2]


# --- tools: MOCK marking --------------------------------------------------------

def test_profile_falls_back_to_marked_fixture_when_endpoint_missing(client):
    err, out = call(client, "get_building_profile", {"building_id": "BPS-124"})
    assert not err
    if out["mode"] == "MOCK":  # until Person 1's endpoint lands
        assert "not implemented" in out["mock_reason"] or "unavailable" in out["mock_reason"]
        assert out["fixture"] == "building_profiles.json"
        assert "MOCK" in out["note"]
    assert out["data"]["building_id"] == "BPS-124"


def test_live_mode_never_uses_fixture(client, monkeypatch):
    monkeypatch.setenv("MCP_DATA_MODE", "live")
    err, out = call(client, "get_building_profile", {"building_id": "BPS-124"})
    if err:
        assert "not implemented" in out or "unavailable" in out
    else:
        assert out["mode"] == "LIVE"


def test_fixture_mode_marks_mock(client, monkeypatch):
    monkeypatch.setenv("MCP_DATA_MODE", "fixtures")
    err, out = call(client, "get_evidence", {"building_id": "BPS-124", "system": "Boiler"})
    assert not err and out["mode"] == "MOCK" and out["mock_reason"] == "MCP_DATA_MODE=fixtures"
    assert all(r["building_id"] == "BPS-124" for r in out["data"])


def test_building_not_in_fixture_is_an_error_not_invented(client, monkeypatch):
    monkeypatch.setenv("MCP_DATA_MODE", "fixtures")
    err, out = call(client, "get_building_profile", {"building_id": "BPS-999"})
    assert err and "not in the fixture set" in out


def test_illustrative_portfolio_is_labelled(client, monkeypatch):
    monkeypatch.setenv("MCP_DATA_MODE", "fixtures")
    err, out = call(client, "optimize_portfolio", {"snapshot_id": "snap-raw"})
    assert not err and "NOT solver output" in out["note"]


def test_bad_arguments_are_tool_errors(client):
    err, out = call(client, "get_building_profile", {"building_id": "124"})
    assert err and "BPS-123" in out
    err, out = call(client, "no_such_tool")
    assert err and "unknown tool" in out


# --- propose_override can only propose ----------------------------------------------

def _proposal_args(**kw):
    a = {"building_id": "BPS-124", "system": "Boiler", "field": "condition", "original": "2",
         "proposed_condition": 5, "proposed_cost_line": "replacement",
         "evidence_ids": ["ev-tb-boiler-tickets"], "reason": "171 boiler-failure tickets",
         "uncertainty": "Tickets are a signal, not an engineering rating."}
    a.update(kw)
    return a


def test_propose_override_is_always_proposed(client):
    err, out = call(client, "propose_override", _proposal_args(status="accepted", reviewer="agent"))
    assert not err
    assert out["data"]["status"] == "proposed" and out["data"]["reviewer"] is None
    listed = client.get("/api/agent/proposals").json()
    assert [p["status"] for p in listed] == ["proposed"]


def test_propose_override_requires_citations(client):
    err, out = call(client, "propose_override", _proposal_args(evidence_ids=[]))
    assert err and "evidence" in out


def test_tool_calls_logged_as_grok_bot_run(client):
    sid = rpc(client, "initialize", {"clientInfo": {"name": "grok"}}).headers["mcp-session-id"]
    rpc(client, "tools/call", {"name": "backend_status", "arguments": {}}, headers={"Mcp-Session-Id": sid})
    run = client.get(f"/api/agent/runs/{sid}").json()
    assert run["mode"] == "grok_bot" and run["client"] == "grok"
    assert [s["tool"] for s in run["steps"]] == ["backend_status"]


def test_registry_excludes_approval():
    assert not {"review_override", "approve_plan", "create_decision"} & set(TOOLS_BY_NAME)


def test_agent_proposal_lands_in_governance_review_queue(client):
    from app.governance import overrides as gov
    err, out = call(client, "propose_override", _proposal_args())
    assert not err
    stored = gov.get_override(out["data"]["id"])
    assert stored.status.value == "proposed"
    audit = client.get("/api/audit", params={"target_id": stored.id}).json()
    assert audit and audit[0]["actor"] == "agent"


def test_agent_cannot_review_through_governance():
    from app.governance import overrides as gov
    p = proposals.propose(**{k: v for k, v in _proposal_args().items()})
    from app.contracts import ReviewStatus
    for actor in ("agent", "grok", "mcp"):
        with pytest.raises(Exception) as ei:
            gov.review_override(p.id, status=ReviewStatus.ACCEPTED, reviewer=actor, review_reason="self-approve")
        assert not isinstance(ei.value, (TypeError, AttributeError)), ei.value
    assert gov.get_override(p.id).status.value == "proposed"


def test_no_fixture_substituted_once_real_data_is_live(monkeypatch):
    import asyncio
    from app.mcp import tools as T

    async def not_live():
        raise T.NotLive("GET /api/conflicts is not implemented on the backend yet")

    async def yes():
        return True

    async def no():
        return False

    monkeypatch.setattr(T, "data_layer_live", yes)
    with pytest.raises(T.ToolError, match="no mock fixture is substituted"):
        asyncio.run(T._live_or_fixture(not_live, "override_proposal_techboston.json", lambda d: d))
    monkeypatch.setattr(T, "data_layer_live", no)
    out = asyncio.run(T._live_or_fixture(not_live, "override_proposal_techboston.json", lambda d: d))
    assert out["mode"] == "MOCK"


def test_escalate_records_escalated_without_proposed_value(client):
    args = _proposal_args(escalate=True)
    for k in ("proposed_condition", "proposed_cost_line"):
        args.pop(k)
    err, out = call(client, "propose_override", args)
    assert not err and out["data"]["status"] == "escalated" and "ESCALATED" in out["note"]


def test_one_open_proposal_per_system(client):
    err, first = call(client, "propose_override", _proposal_args())
    assert not err
    err, out = call(client, "propose_override", _proposal_args(field="cost_line", proposed_condition=None))
    assert err and first["data"]["id"] in out and "One proposal per system" in out
    err, _ = call(client, "propose_override", _proposal_args(system="Roof"))
    assert not err  # a different system is fine


def test_backend_status_reports_mounted_routes(client):
    err, out = call(client, "backend_status")
    assert not err
    d = out["data"]
    assert "/api/buildings" in d["mounted_api_routes"] and "/api/agent/investigate" in d["mounted_api_routes"]
    assert d["mock_fallback_active"] == (not d["real_data_live"])


def test_check_existing_projects_returns_labelled_commitments(client):
    import os
    if not os.environ.get("GROKATHON_DATA") or not os.path.isdir(os.environ["GROKATHON_DATA"]):
        pytest.skip("needs GROKATHON_DATA")
    err, out = call(client, "check_existing_projects", {"building_id": "BPS-079"})
    assert not err, out
    assert out["mode"] == "LIVE" and "never add it" in out["note"]
    rows = out["data"]["commitments"]
    program = [r for r in rows if r["budget_is_program_total"]]
    single = [r for r in rows if not r["budget_is_program_total"] and r["building_ids"] == ["BPS-079"]]
    assert program and single  # the trap case: a repeated program budget next to a real one
    if "summary" in out["data"]:  # direct-module path; the endpoint may return rows only
        assert out["data"]["summary"]["single_building_budget_usd"] == sum(r["total_budget_usd"] for r in single)

"""Hardening of the public MCP endpoint: rate limits, size caps, read-only switch, request log."""

import json

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.mcp import guard, proposals

TOKEN = "test-mcp-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    monkeypatch.setenv("MCP_REQUEST_LOG", "")
    guard.REQUESTS.reset()
    guard.AUTH_FAILURES.reset()
    proposals.clear()
    yield
    guard.REQUESTS.reset()
    guard.AUTH_FAILURES.reset()


@pytest.fixture
def client():
    return TestClient(app)


def test_per_ip_rate_limit_returns_429_with_retry_after(client, monkeypatch):
    monkeypatch.setenv("MCP_RATE_PER_MIN", "5")
    hdr = {**AUTH, "X-Forwarded-For": "203.0.113.7"}
    codes = [client.post("/api/mcp", json=PING, headers=hdr).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    r = client.post("/api/mcp", json=PING, headers=hdr)
    assert int(r.headers["retry-after"]) >= 1
    # a different client is unaffected
    assert client.post("/api/mcp", json=PING, headers={**AUTH, "X-Forwarded-For": "198.51.100.9"}).status_code == 200


def test_global_rate_limit(client, monkeypatch):
    monkeypatch.setenv("MCP_RATE_GLOBAL_PER_MIN", "3")
    codes = [client.post("/api/mcp", json=PING, headers={**AUTH, "X-Forwarded-For": f"10.0.0.{i}"}).status_code
             for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_repeated_auth_failures_get_429(client, monkeypatch):
    monkeypatch.setenv("MCP_AUTH_FAIL_PER_MIN", "3")
    hdr = {"Authorization": "Bearer wrong", "X-Forwarded-For": "203.0.113.50"}
    codes = [client.post("/api/mcp", json=PING, headers=hdr).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 429, 429]


def test_body_too_large_is_413(client, monkeypatch):
    monkeypatch.setenv("MCP_MAX_BODY_BYTES", "200")
    big = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": "x" * 500}}
    assert client.post("/api/mcp", json=big, headers=AUTH).status_code == 413


def test_batch_too_large_is_413(client, monkeypatch):
    monkeypatch.setenv("MCP_MAX_BATCH", "2")
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(3)]
    assert client.post("/api/mcp", json=batch, headers=AUTH).status_code == 413


def test_read_only_mode_hides_and_refuses_propose(client, monkeypatch):
    monkeypatch.setenv("MCP_ALLOW_PROPOSALS", "0")
    tools = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=AUTH).json()
    assert "propose_override" not in {t["name"] for t in tools["result"]["tools"]}
    r = client.post("/api/mcp", headers=AUTH, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "propose_override", "arguments": {"building_id": "BPS-124", "system": "Roof", "field": "condition",
                                                  "proposed_condition": 4, "evidence_ids": ["e"], "reason": "r",
                                                  "uncertainty": "u"}}}).json()["result"]
    assert r["isError"] and "read-only" in r["content"][0]["text"]
    assert proposals.list_proposals() == []


def test_request_log_records_tools_but_not_token_or_args(client):
    client.post("/api/mcp", headers={**AUTH, "X-Forwarded-For": "203.0.113.77"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "backend_status", "arguments": {"secret_arg": "zzz"}}})
    entry = [e for e in guard.recent_requests() if e["ip"] == "203.0.113.77"][-1]
    assert entry["tools"] == ["backend_status"] and entry["status"] == 200
    dumped = json.dumps(entry)
    assert TOKEN not in dumped and "zzz" not in dumped


def test_refused_requests_are_logged(client):
    client.post("/api/mcp", json=PING, headers={"X-Forwarded-For": "203.0.113.88"})
    entry = [e for e in guard.recent_requests() if e["ip"] == "203.0.113.88"][-1]
    assert entry["status"] == 401 and entry["note"] == "refused"


def test_sliding_window_expires():
    w = guard.SlidingWindow(window_s=60)
    assert w.hit("k", 1, now=0.0) == (True, 0)
    assert w.hit("k", 1, now=30.0)[0] is False
    assert w.hit("k", 1, now=61.0) == (True, 0)


def test_request_log_endpoint_needs_token(client):
    assert client.get("/api/agent/mcp-requests").status_code == 401
    assert client.get("/api/agent/mcp-requests", headers=AUTH).status_code == 200

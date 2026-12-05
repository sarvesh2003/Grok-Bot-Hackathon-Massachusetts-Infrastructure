"""Model interface tests. No network: httpx.MockTransport stands in for the API."""

import json

import httpx
import pytest

from app.agent.model import CallLog, GrokClient, ModelError, ModelNotConfigured


def _ok(content=None, tool_calls=None):
    return httpx.Response(200, json={
        "model": "grok-test",
        "choices": [{"finish_reason": "tool_calls" if tool_calls else "stop",
                     "message": {"role": "assistant", "content": content, "tool_calls": tool_calls}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    })


def _client(handler, **kw):
    log = CallLog(None)
    c = GrokClient(api_key="test-key", model="grok-test", transport=httpx.MockTransport(handler),
                   call_log=log, **kw)
    return c, log


def test_plain_reply_logged_without_prompt_text():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return _ok("hello")

    c, log = _client(handler)
    r = c.chat([{"role": "user", "content": "secret excerpt"}], run_id="r1")
    assert r.content == "hello" and r.tool_calls == []
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["temperature"] == 0.0
    [e] = log.entries("r1")
    assert e.status == "ok" and e.usage["prompt_tokens"] == 10 and len(e.prompt_hash) == 16
    assert "secret excerpt" not in json.dumps(e.__dict__)


def test_tool_calls_parsed_and_logged():
    tc = [{"id": "t1", "type": "function",
           "function": {"name": "get_building_profile", "arguments": '{"building_id": "BPS-124"}'}}]
    c, log = _client(lambda req: _ok(None, tc))
    tool = {"type": "function", "function": {"name": "get_building_profile", "parameters": {"type": "object"}}}
    r = c.chat([{"role": "user", "content": "x"}], tools=[tool])
    assert r.tool_calls[0].name == "get_building_profile"
    assert r.tool_calls[0].arguments == {"building_id": "BPS-124"}
    e = log.entries()[0]
    assert e.tools_offered == ["get_building_profile"] and e.tools_called == ["get_building_profile"]
    msg = r.assistant_message()
    assert msg["tool_calls"][0]["function"]["name"] == "get_building_profile"


def test_bad_tool_arguments_are_flagged_not_dropped():
    tc = [{"id": "t1", "type": "function", "function": {"name": "f", "arguments": "{not json"}}]
    c, _ = _client(lambda req: _ok(None, tc))
    r = c.chat([{"role": "user", "content": "x"}])
    assert r.tool_calls[0].arguments_error and r.tool_calls[0].arguments["_raw"] == "{not json"


def test_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr("app.agent.model.time.sleep", lambda s: None)
    n = {"i": 0}

    def handler(req):
        n["i"] += 1
        return httpx.Response(503, text="busy") if n["i"] < 3 else _ok("ok")

    c, log = _client(handler, retries=2)
    assert c.chat([{"role": "user", "content": "x"}]).content == "ok"
    assert log.entries()[0].attempts == 3


def test_non_retryable_error_raises_and_logs(monkeypatch):
    monkeypatch.setattr("app.agent.model.time.sleep", lambda s: None)
    c, log = _client(lambda req: httpx.Response(401, text="bad key"))
    with pytest.raises(ModelError, match="401"):
        c.chat([{"role": "user", "content": "x"}])
    e = log.entries()[0]
    assert e.status == "error" and e.attempts == 1


def test_timeout_retries_then_raises(monkeypatch):
    monkeypatch.setattr("app.agent.model.time.sleep", lambda s: None)

    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    c, log = _client(handler, retries=1)
    with pytest.raises(ModelError, match="ReadTimeout"):
        c.chat([{"role": "user", "content": "x"}])
    assert log.entries()[0].attempts == 2


def test_no_key_raises_not_configured():
    log = CallLog(None)
    c = GrokClient(api_key="", call_log=log)
    with pytest.raises(ModelNotConfigured):
        c.chat([{"role": "user", "content": "x"}])
    assert log.entries()[0].error == "XAI_API_KEY not set"


def test_grok_api_key_name_accepted(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.setenv("GROK_API_KEY", "from-grok-var")
    assert GrokClient(call_log=CallLog(None)).api_key == "from-grok-var"

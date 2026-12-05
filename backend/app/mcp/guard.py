"""Hardening for the public MCP endpoint: rate limits, size caps, concurrency caps, request log.

All limits are configurable by environment variable and apply only to /api/mcp.

    MCP_RATE_PER_MIN       requests per client IP per minute (default 240; Grok Bot opens a
                           new session per tool call, so one tool call is ~3 requests)
    MCP_RATE_GLOBAL_PER_MIN requests per minute across all clients (default 1200)
    MCP_AUTH_FAIL_PER_MIN  failed-auth attempts per IP per minute before 429 (default 20)
    MCP_MAX_BODY_BYTES     request body cap (default 65536)
    MCP_MAX_BATCH          JSON-RPC messages per batch (default 20)
    MCP_HEAVY_CONCURRENCY  concurrent solver-backed tool calls (default 2)
    MCP_ALLOW_PROPOSALS    "0" makes the endpoint read-only (propose_override hidden and refused)
    MCP_REQUEST_LOG        JSONL path (default ~/.schoolimpact/mcp_requests.jsonl; "" = memory only)

The request log records time, client IP, JSON-RPC methods, tool names, status and latency.
It never records the token or tool arguments.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

HEAVY_TOOLS = {"optimize_portfolio", "counterfactual", "compare_portfolios"}


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def max_body_bytes() -> int:
    return _int_env("MCP_MAX_BODY_BYTES", 65536)


def max_batch() -> int:
    return _int_env("MCP_MAX_BATCH", 20)


def proposals_allowed() -> bool:
    return os.environ.get("MCP_ALLOW_PROPOSALS", "1").strip().lower() not in {"0", "false", "no", "off"}


class SlidingWindow:
    """Counts events per key over the last `window_s` seconds."""

    def __init__(self, window_s: float = 60.0):
        self.window_s = window_s
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, now: Optional[float] = None) -> tuple[bool, int]:
        """Record one event; return (allowed, retry_after_s). Refused events are not counted."""
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._events.setdefault(key, deque())
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(self.window_s - (now - q[0])) + 1)
            q.append(now)
            if len(self._events) > 10_000:  # bound memory under a flood of distinct keys
                for k in [k for k, v in self._events.items() if not v][:5_000]:
                    self._events.pop(k, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


REQUESTS = SlidingWindow()
AUTH_FAILURES = SlidingWindow()
_heavy_sem: Optional[asyncio.Semaphore] = None
_heavy_loop: Optional[asyncio.AbstractEventLoop] = None


def heavy_semaphore() -> asyncio.Semaphore:
    """One semaphore per event loop (tests create several loops)."""
    global _heavy_sem, _heavy_loop
    loop = asyncio.get_running_loop()
    if _heavy_sem is None or _heavy_loop is not loop:
        _heavy_sem, _heavy_loop = asyncio.Semaphore(_int_env("MCP_HEAVY_CONCURRENCY", 2)), loop
    return _heavy_sem


def client_ip(headers, peer: Optional[str]) -> str:
    """Tailscale Funnel proxies requests, so the real client is the first X-Forwarded-For hop."""
    xff = headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip() or (peer or "unknown")
    return peer or "unknown"


def check_rate(ip: str) -> tuple[bool, int, str]:
    ok, retry = REQUESTS.hit("global", _int_env("MCP_RATE_GLOBAL_PER_MIN", 1200))
    if not ok:
        return False, retry, "server busy: global MCP rate limit reached"
    ok, retry = REQUESTS.hit(f"ip:{ip}", _int_env("MCP_RATE_PER_MIN", 240))
    if not ok:
        return False, retry, "rate limit: too many MCP requests from this client"
    return True, 0, ""


def auth_failures_exceeded(ip: str) -> tuple[bool, int]:
    """Call after a failed auth. True if this IP has failed too often (respond 429)."""
    ok, retry = AUTH_FAILURES.hit(f"ip:{ip}", _int_env("MCP_AUTH_FAIL_PER_MIN", 20))
    return (not ok), retry


# ---------------------------------------------------------------------------
# Request log
# ---------------------------------------------------------------------------

_LOG: deque[dict] = deque(maxlen=2000)
_LOG_LOCK = threading.Lock()


def _log_path() -> Optional[Path]:
    v = os.environ.get("MCP_REQUEST_LOG")
    if v is None:
        return Path.home() / ".schoolimpact" / "mcp_requests.jsonl"
    return Path(v).expanduser() if v else None


def log_request(ip: str, status: int, ms: int, methods: list[str], tools: list[str],
                note: Optional[str] = None) -> None:
    entry = {"at": datetime.now(timezone.utc).isoformat(), "ip": ip, "status": status, "ms": ms,
             "methods": methods, "tools": tools}
    if note:
        entry["note"] = note
    with _LOG_LOCK:
        _LOG.append(entry)
        path = _log_path()
        if path:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
            except OSError:
                pass


def recent_requests() -> list[dict]:
    with _LOG_LOCK:
        return list(_LOG)


def summarize_payload(payload) -> tuple[list[str], list[str]]:
    msgs = payload if isinstance(payload, list) else [payload]
    methods, tools = [], []
    for m in msgs:
        if isinstance(m, dict):
            methods.append(str(m.get("method")))
            if m.get("method") == "tools/call" and isinstance(m.get("params"), dict):
                tools.append(str(m["params"].get("name")))
    return methods, tools

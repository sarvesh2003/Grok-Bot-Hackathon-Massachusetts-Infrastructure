"""The single model interface. Every model call in the backend goes through here.

Swappable: anything implementing `ModelClient.chat` can replace `GrokClient`
(e.g. a City-approved model). Configuration comes from environment variables;
the API key is never written to the repo.

Env:
    XAI_API_KEY      Grok API key (required for live calls; GROK_API_KEY also accepted).
                     Read from the environment or a gitignored .env at the repo root.
    GROK_MODEL       model name (default below)
    GROK_BASE_URL    OpenAI-compatible base URL (default https://api.x.ai/v1)
    AGENT_CALL_LOG   JSONL path for the call log (default ~/.schoolimpact/agent_calls.jsonl,
                     outside the repo); set to "" to keep the log in memory only

Every call is logged: prompt hash, model, tools offered, tools called, latency,
status, token usage. The prompt text itself is not logged (it may hold excerpts).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol

import httpx

log = logging.getLogger("schoolimpact.agent.model")

DEFAULT_MODEL = "grok-4.7"   # override with GROK_MODEL; see GrokClient.list_models()
DEFAULT_BASE_URL = "https://api.x.ai/v1"
DEFAULT_TIMEOUT_S = 90.0
DEFAULT_RETRIES = 2
RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}


class ModelError(RuntimeError):
    """A model call failed after retries. Callers surface it; they never fake output."""


class ModelNotConfigured(ModelError):
    """No API key. The agent must report this, not fall back silently."""


# ---------------------------------------------------------------------------
# Results and log records
# ---------------------------------------------------------------------------


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]          # parsed JSON; {"_raw": str} if unparseable
    arguments_error: Optional[str] = None


@dataclass
class ChatResult:
    content: Optional[str]
    tool_calls: list[ToolCall]
    finish_reason: Optional[str]
    model: str
    call_id: str
    latency_ms: int
    usage: dict[str, Any] = field(default_factory=dict)

    def assistant_message(self) -> dict[str, Any]:
        """The assistant turn to append to the transcript before tool results."""
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": tc.arguments.get("_raw")
                        if tc.arguments_error
                        else json.dumps(tc.arguments),
                    },
                }
                for tc in self.tool_calls
            ]
        return msg


@dataclass
class CallLogEntry:
    call_id: str
    at: str
    provider: str
    model: str
    prompt_hash: str
    n_messages: int
    tools_offered: list[str]
    tools_called: list[str]
    latency_ms: int
    status: str                        # "ok" | "error"
    attempts: int
    error: Optional[str] = None
    usage: dict[str, Any] = field(default_factory=dict)
    run_id: Optional[str] = None


class CallLog:
    """Thread-safe in-memory ring buffer, mirrored to a JSONL file when configured."""

    def __init__(self, path: Optional[str], maxlen: int = 2000):
        self._buf: deque[CallLogEntry] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._path = Path(path).expanduser() if path else None

    def add(self, entry: CallLogEntry) -> None:
        with self._lock:
            self._buf.append(entry)
            if self._path:
                try:
                    self._path.parent.mkdir(parents=True, exist_ok=True)
                    with self._path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(asdict(entry)) + "\n")
                except OSError as e:  # logging must never break a call
                    log.warning("call log write failed: %s", e)
        log.info(
            "model call %s %s status=%s tools=%s %dms",
            entry.call_id, entry.model, entry.status, entry.tools_called, entry.latency_ms,
        )

    def entries(self, run_id: Optional[str] = None) -> list[CallLogEntry]:
        with self._lock:
            items = list(self._buf)
        return [e for e in items if run_id is None or e.run_id == run_id]


def load_dotenv() -> None:
    """Load KEY=VALUE lines from a gitignored .env at the repo root or backend/.

    Existing environment variables win. No dependency on python-dotenv.
    """
    here = Path(__file__).resolve()
    for candidate in (here.parents[3] / ".env", here.parents[2] / ".env"):
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            os.environ.setdefault(k, v.strip().strip('"').strip("'"))


load_dotenv()


def _api_key_from_env() -> str:
    return os.environ.get("XAI_API_KEY") or os.environ.get("GROK_API_KEY") or ""


def _default_log_path() -> Optional[str]:
    v = os.environ.get("AGENT_CALL_LOG")
    if v is None:
        return str(Path.home() / ".schoolimpact" / "agent_calls.jsonl")
    return v or None


CALL_LOG = CallLog(_default_log_path())


class CallBudget:
    """Hard cap on live model calls per process, to protect scarce API credits.

    Env GROK_MAX_CALLS (default 60). Exceeding it raises ModelError; it never
    falls back to fake output.
    """

    def __init__(self, limit: Optional[int] = None):
        self.limit = limit if limit is not None else int(os.environ.get("GROK_MAX_CALLS", "60"))
        self.used = 0
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            if self.used >= self.limit:
                raise ModelError(f"model call budget exhausted ({self.used}/{self.limit}); "
                                 "raise GROK_MAX_CALLS to allow more")
            self.used += 1

    def remaining(self) -> int:
        with self._lock:
            return max(self.limit - self.used, 0)


CALL_BUDGET = CallBudget()


def prompt_hash(messages: list[dict[str, Any]], tools: Optional[list[dict[str, Any]]]) -> str:
    blob = json.dumps({"m": messages, "t": tools or []}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------


class ModelClient(Protocol):
    provider: str
    model: str

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
        *,
        tool_choice: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 2000,
        run_id: Optional[str] = None,
    ) -> ChatResult: ...


class GrokClient:
    """xAI Grok over its OpenAI-compatible chat completions API."""

    provider = "xai"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        retries: int = DEFAULT_RETRIES,
        transport: Optional[httpx.BaseTransport] = None,
        call_log: Optional[CallLog] = None,
        budget: Optional[CallBudget] = None,
    ):
        self._budget = budget or CALL_BUDGET
        self.api_key = api_key if api_key is not None else _api_key_from_env()
        self.model = model or os.environ.get("GROK_MODEL") or DEFAULT_MODEL
        self.base_url = (base_url or os.environ.get("GROK_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout_s = timeout_s
        self.retries = retries
        self._transport = transport
        self._log = call_log or CALL_LOG

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout_s, transport=self._transport)

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
        *,
        tool_choice: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 2000,
        run_id: Optional[str] = None,
    ) -> ChatResult:
        call_id = "call-" + uuid.uuid4().hex[:12]
        tools_offered = [t.get("function", {}).get("name", "?") for t in (tools or [])]
        entry = CallLogEntry(
            call_id=call_id,
            at=datetime.now(timezone.utc).isoformat(),
            provider=self.provider,
            model=self.model,
            prompt_hash=prompt_hash(messages, tools),
            n_messages=len(messages),
            tools_offered=tools_offered,
            tools_called=[],
            latency_ms=0,
            status="error",
            attempts=0,
            run_id=run_id,
        )
        if not self.configured:
            entry.error = "XAI_API_KEY not set"
            self._log.add(entry)
            raise ModelNotConfigured("XAI_API_KEY is not set; live Grok calls are unavailable")
        try:
            self._budget.take()
        except ModelError as e:
            entry.error = str(e)
            self._log.add(entry)
            raise

        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = tool_choice or "auto"

        t0 = time.monotonic()
        last_err: Optional[str] = None
        data: Optional[dict[str, Any]] = None
        with self._client() as http:
            for attempt in range(self.retries + 1):
                entry.attempts = attempt + 1
                try:
                    r = http.post(
                        f"{self.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=body,
                    )
                except (httpx.TimeoutException, httpx.TransportError) as e:
                    last_err = f"{type(e).__name__}: {e}"
                else:
                    if r.status_code == 200:
                        data = r.json()
                        break
                    last_err = f"HTTP {r.status_code}: {r.text[:300]}"
                    if r.status_code not in RETRYABLE_STATUS:
                        break
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 8))

        entry.latency_ms = int((time.monotonic() - t0) * 1000)
        if data is None:
            entry.error = last_err
            self._log.add(entry)
            raise ModelError(f"Grok call failed after {entry.attempts} attempt(s): {last_err}")

        try:
            choice = data["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError) as e:
            entry.error = f"malformed response: {e}"
            self._log.add(entry)
            raise ModelError(entry.error) from e

        calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
                err = None
                if not isinstance(args, dict):
                    args, err = {"_raw": raw}, "arguments are not a JSON object"
            except json.JSONDecodeError as e:
                args, err = {"_raw": raw}, f"invalid JSON: {e}"
            calls.append(ToolCall(id=tc.get("id") or uuid.uuid4().hex[:8], name=fn.get("name", ""),
                                  arguments=args, arguments_error=err))

        entry.status = "ok"
        entry.tools_called = [c.name for c in calls]
        entry.usage = data.get("usage") or {}
        entry.model = data.get("model") or self.model
        self._log.add(entry)
        return ChatResult(
            content=msg.get("content"),
            tool_calls=calls,
            finish_reason=choice.get("finish_reason"),
            model=entry.model,
            call_id=call_id,
            latency_ms=entry.latency_ms,
            usage=entry.usage,
        )

    def list_models(self) -> list[str]:
        if not self.configured:
            raise ModelNotConfigured("XAI_API_KEY is not set")
        with self._client() as http:
            r = http.get(f"{self.base_url}/models", headers={"Authorization": f"Bearer {self.api_key}"})
            r.raise_for_status()
            return [m.get("id") for m in r.json().get("data", [])]


def get_model_client() -> ModelClient:
    """The configured client. Swap the implementation here to change models."""
    return GrokClient()

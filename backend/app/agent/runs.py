"""Agent run log: which tools ran, with what input, how long, in which mode.

`mode` is set from how the run actually happened and never upgraded:
    grok_bot  - an external client called our MCP server (expected to be Grok Bot; `client`
                holds the name the client reported in its MCP handshake, which we cannot verify)
    grok_api  - our backend loop called the Grok API
    manual    - a person (or a script) called the tools directly
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel

Mode = Literal["grok_bot", "grok_api", "manual"]


class RunStep(BaseModel):
    tool: str
    input: dict[str, Any]
    output_summary: str
    ms: int
    ok: bool = True
    at: datetime


class AgentRun(BaseModel):
    run_id: str
    mode: Mode
    status: str = "running"            # running | done | error | aborted
    question: Optional[str] = None
    client: Optional[str] = None       # e.g. MCP clientInfo name
    steps: list[RunStep] = []
    started_at: datetime
    finished_at: Optional[datetime] = None
    error: Optional[str] = None


_RUNS: dict[str, AgentRun] = {}
_LOCK = threading.Lock()


def new_run(mode: Mode, *, run_id: Optional[str] = None, question: Optional[str] = None,
            client: Optional[str] = None) -> AgentRun:
    run = AgentRun(run_id=run_id or f"run-{uuid.uuid4().hex[:12]}", mode=mode, question=question,
                   client=client, started_at=datetime.now(timezone.utc))
    with _LOCK:
        _RUNS[run.run_id] = run
    return run


def get_run(run_id: str) -> Optional[AgentRun]:
    with _LOCK:
        return _RUNS.get(run_id)


def get_or_create(run_id: str, mode: Mode, client: Optional[str] = None) -> AgentRun:
    with _LOCK:
        run = _RUNS.get(run_id)
        if run is None:
            run = AgentRun(run_id=run_id, mode=mode, client=client, started_at=datetime.now(timezone.utc))
            _RUNS[run_id] = run
        return run


def list_runs() -> list[AgentRun]:
    with _LOCK:
        return sorted(_RUNS.values(), key=lambda r: r.started_at, reverse=True)


def summarize(output: Any, limit: int = 240) -> str:
    text = output if isinstance(output, str) else json.dumps(output, default=str)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def add_step(run: AgentRun, tool: str, tool_input: dict[str, Any], output: Any, ms: int, ok: bool) -> None:
    step = RunStep(tool=tool, input=tool_input, output_summary=summarize(output), ms=ms, ok=ok,
                   at=datetime.now(timezone.utc))
    with _LOCK:
        run.steps.append(step)


def finish(run: AgentRun, status: str = "done", error: Optional[str] = None) -> None:
    with _LOCK:
        run.status = status
        run.error = error
        run.finished_at = datetime.now(timezone.utc)

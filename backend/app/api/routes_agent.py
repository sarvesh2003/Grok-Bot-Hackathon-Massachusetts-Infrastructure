"""Agent endpoints owned by Person 3.

The MCP endpoint is POST /api/mcp (Streamable HTTP, bearer token).
"""

from __future__ import annotations

import json
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from app.agent import runs
from app.agent.loop import InvestigateRequest, InvestigateResult, investigate
from app.agent.model import ModelNotConfigured
from app.contracts import OverrideProposal
from app.mcp import guard, proposals
from app.mcp.server import check_auth, handle

router = APIRouter(prefix="/api", tags=["agent"])

# P3-B: POST /api/agent/draft, GET /api/eval (router has no prefix; this one adds /api)
from app.agent.routes_drafts import router as _drafts_router  # noqa: E402

router.include_router(_drafts_router)


# ---------------------------------------------------------------------------
# MCP (Streamable HTTP)
# ---------------------------------------------------------------------------


async def _gate(request: Request) -> tuple[Optional[Response], str]:
    """Rate limit, then auth. Returns (error response or None, client ip)."""
    ip = guard.client_ip(request.headers, request.client.host if request.client else None)
    ok, retry, why = guard.check_rate(ip)
    if not ok:
        return JSONResponse({"detail": why}, status_code=429, headers={"Retry-After": str(retry)}), ip
    ok, status, message = check_auth(request.headers.get("authorization"))
    if not ok:
        if status == 401:
            exceeded, retry = guard.auth_failures_exceeded(ip)
            if exceeded:
                return JSONResponse({"detail": "too many failed authentication attempts"}, status_code=429,
                                    headers={"Retry-After": str(retry)}), ip
        return JSONResponse({"detail": message}, status_code=status,
                            headers={"WWW-Authenticate": "Bearer"} if status == 401 else None), ip
    return None, ip


async def _read_capped(request: Request, cap: int) -> Optional[bytes]:
    """Read the body, giving up (None) as soon as it exceeds `cap` bytes."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > cap:
        return None
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > cap:
            return None
    return bytes(buf)


@router.post("/mcp")
async def mcp_post(request: Request) -> Response:
    t0 = time.monotonic()
    err, ip = await _gate(request)
    if err is not None:
        guard.log_request(ip, err.status_code, int((time.monotonic() - t0) * 1000), [], [], "refused")
        return err
    body = await _read_capped(request, guard.max_body_bytes())
    if body is None:
        guard.log_request(ip, 413, int((time.monotonic() - t0) * 1000), [], [], "body too large")
        return JSONResponse({"detail": f"request body exceeds {guard.max_body_bytes()} bytes"}, status_code=413)
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        guard.log_request(ip, 400, int((time.monotonic() - t0) * 1000), [], [], "parse error")
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
                            status_code=400)
    if isinstance(payload, list) and len(payload) > guard.max_batch():
        guard.log_request(ip, 413, int((time.monotonic() - t0) * 1000), [], [], "batch too large")
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32600, "message": f"batch exceeds {guard.max_batch()} messages"}},
                            status_code=413)
    methods, tools = guard.summarize_payload(payload)
    res = await handle(payload, request.headers.get("mcp-session-id"))
    guard.log_request(ip, res.status, int((time.monotonic() - t0) * 1000), methods, tools)
    headers = {"Mcp-Session-Id": res.session_id} if res.session_id else {}
    if res.body is None:
        return Response(status_code=res.status, headers=headers)
    return JSONResponse(res.body, status_code=res.status, headers=headers)


@router.get("/mcp")
async def mcp_get(request: Request) -> Response:
    # No server-initiated stream; the spec allows 405 here.
    err, _ = await _gate(request)
    if err is not None:
        return err
    return Response(status_code=405, headers={"Allow": "POST, DELETE"})


@router.delete("/mcp")
async def mcp_delete(request: Request) -> Response:
    err, _ = await _gate(request)
    if err is not None:
        return err
    sid = request.headers.get("mcp-session-id")
    run = runs.get_run(sid) if sid else None
    if run and run.status == "running":
        runs.finish(run, "done")
    return Response(status_code=204)


@router.get("/agent/mcp-requests")
async def mcp_requests(request: Request) -> Response:
    """Recent MCP requests (ip, methods, tools, status, ms). Needs the MCP bearer token, because on a
    public deployment this would otherwise expose client IPs."""
    err, _ = await _gate(request)
    if err is not None:
        return err
    return JSONResponse(guard.recent_requests())


# ---------------------------------------------------------------------------
# Agent runs and proposals
# ---------------------------------------------------------------------------


@router.post("/agent/investigate")
async def post_investigate(req: InvestigateRequest) -> InvestigateResult:
    """Run an investigation. mode=auto uses the Grok API if configured, else the
    deterministic manual path; the response says which ran."""
    try:
        return await investigate(req)
    except ModelNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))


@router.get("/agent/runs")
def list_agent_runs() -> list[runs.AgentRun]:
    return runs.list_runs()


@router.get("/agent/runs/{run_id}")
def get_agent_run(run_id: str) -> runs.AgentRun:
    run = runs.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no agent run {run_id}")
    return run


@router.get("/agent/proposals")
def list_agent_proposals(building_id: Optional[str] = None) -> list[OverrideProposal]:
    """Override proposals the agent created (status always `proposed`)."""
    return proposals.list_proposals(building_id)

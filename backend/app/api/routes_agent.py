"""Agent endpoints owned by Person 3.

The MCP endpoint is POST /api/mcp (Streamable HTTP, bearer token).
"""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from app.agent import runs
from app.agent.loop import InvestigateRequest, InvestigateResult, investigate
from app.agent.model import ModelNotConfigured
from app.contracts import OverrideProposal
from app.mcp import proposals
from app.mcp.server import check_auth, handle

router = APIRouter(prefix="/api", tags=["agent"])

# P3-B: POST /api/agent/draft, GET /api/eval (router has no prefix; this one adds /api)
from app.agent.routes_drafts import router as _drafts_router  # noqa: E402

router.include_router(_drafts_router)


# ---------------------------------------------------------------------------
# MCP (Streamable HTTP)
# ---------------------------------------------------------------------------


@router.post("/mcp")
async def mcp_post(request: Request) -> Response:
    ok, status, message = check_auth(request.headers.get("authorization"))
    if not ok:
        return JSONResponse({"detail": message}, status_code=status,
                            headers={"WWW-Authenticate": "Bearer"} if status == 401 else None)
    try:
        payload = json.loads(await request.body())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
                            status_code=400)
    res = await handle(payload, request.headers.get("mcp-session-id"))
    headers = {"Mcp-Session-Id": res.session_id} if res.session_id else {}
    if res.body is None:
        return Response(status_code=res.status, headers=headers)
    return JSONResponse(res.body, status_code=res.status, headers=headers)


@router.get("/mcp")
async def mcp_get(request: Request) -> Response:
    # No server-initiated stream; the spec allows 405 here.
    ok, status, message = check_auth(request.headers.get("authorization"))
    if not ok:
        return JSONResponse({"detail": message}, status_code=status)
    return Response(status_code=405, headers={"Allow": "POST, DELETE"})


@router.delete("/mcp")
async def mcp_delete(request: Request) -> Response:
    ok, status, message = check_auth(request.headers.get("authorization"))
    if not ok:
        return JSONResponse({"detail": message}, status_code=status)
    sid = request.headers.get("mcp-session-id")
    run = runs.get_run(sid) if sid else None
    if run and run.status == "running":
        runs.finish(run, "done")
    return Response(status_code=204)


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

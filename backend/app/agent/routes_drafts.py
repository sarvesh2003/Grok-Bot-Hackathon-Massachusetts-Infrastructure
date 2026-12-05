"""Draft and eval endpoints (P3-B). Included by routes_agent.router (prefix /api).

POST /api/agent/draft  {kind: family|committee, concern_id?, building_id?, portfolio_id?, mode?}
GET  /api/eval[?refresh=true][&quick=true]
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException

from app.agent import evals
from app.agent.drafts import DraftNotFound, DraftRequest, DraftResult, draft
from app.agent.model import ModelNotConfigured
from app.data import DataUnavailableError

router = APIRouter(tags=["agent-drafts"])


@router.post("/agent/draft")
async def post_draft(req: DraftRequest) -> DraftResult:
    """Draft a family answer or committee brief. Never sent anywhere: staff review it."""
    try:
        result = await draft(req)
    except DraftNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ModelNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    except DataUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))
    if any(s.tool == "model_draft" for s in (await _steps(result.run_id))):
        evals.record_live_draft(result)
    return result


async def _steps(run_id: str):
    from app.agent import runs

    run = runs.get_run(run_id)
    return run.steps if run else []


@router.get("/eval")
async def get_eval(refresh: bool = False, quick: bool = False) -> evals.EvalReport:
    try:
        return await asyncio.to_thread(evals.cached_report, refresh, quick)
    except DataUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))

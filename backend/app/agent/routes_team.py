"""Grok agent team endpoints. POST starts a run and returns at once; GET polls its live state."""

from fastapi import APIRouter, HTTPException

from app.agent import orchestrator
from app.agent.orchestrator import OrchestrateRequest, Orchestration

router = APIRouter(prefix="/api/agent")


@router.post("/orchestrate")
async def post_orchestrate(req: OrchestrateRequest) -> Orchestration:
    if not req.question.strip():
        raise HTTPException(status_code=422, detail="question is empty")
    return orchestrator.start(req)


@router.get("/orchestrations")
def list_orchestrations() -> list[Orchestration]:
    return orchestrator.list_recent()


@router.get("/orchestrations/{oid}")
def get_orchestration(oid: str) -> Orchestration:
    o = orchestrator.get(oid)
    if o is None:
        raise HTTPException(status_code=404, detail=f"no agent team run {oid}")
    return o

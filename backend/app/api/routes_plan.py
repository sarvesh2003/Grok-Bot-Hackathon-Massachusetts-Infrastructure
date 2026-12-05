"""Planning endpoints (Person 2). P2-A: /api/portfolio. P2-B appends options/compare/counterfactual below."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.contracts import PortfolioRequest, PortfolioResult
from app.optimizer.portfolio_service import ServiceUnavailable, run_portfolio

router = APIRouter()


@router.post("/api/portfolio", response_model=PortfolioResult)
def post_portfolio(request: PortfolioRequest) -> PortfolioResult:
    try:
        run = run_portfolio(request)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ServiceUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    if not run.check.ok:
        # Never present a plan that fails the independent check.
        raise HTTPException(status_code=500, detail="independent portfolio check failed: " + run.check.summary())
    return run.result

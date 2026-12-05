"""P2-B planning endpoints. routes_plan.py includes this router
(`router.include_router(app.optimizer.api.router)`), so P2-A and P2-B never edit
the same lines. Paths as in docs/API.md.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.contracts import CalculationRecord, CostScenario, InvestmentOption, OptionKind, ScenarioComparison
from app.optimizer import calculations, scenarios, stress as stress_mod
from app.optimizer.options import get_options
from app.optimizer.portfolio_service import ServiceUnavailable

router = APIRouter()


class CompareBody(BaseModel):
    base_id: str
    alt_id: str


class StressBody(BaseModel):
    portfolio_id: str
    cost_scenario: CostScenario = CostScenario.HIGH
    msba_rate: float = 0.0


class CounterfactualBody(BaseModel):
    portfolio_id: str
    forced: list[tuple[str, OptionKind]]


def _unavailable(e: Exception) -> HTTPException:
    return HTTPException(status_code=503, detail=str(e))


@router.get("/options", response_model=list[InvestmentOption])
def options(snapshot_id: str, building_id: Optional[str] = None) -> list[InvestmentOption]:
    try:
        return get_options(snapshot_id, building_id)
    except ServiceUnavailable as e:
        raise _unavailable(e)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e.args[0]))


@router.post("/compare", response_model=ScenarioComparison)
def compare(body: CompareBody) -> ScenarioComparison:
    try:
        return scenarios.compare_by_id(body.base_id, body.alt_id)
    except ServiceUnavailable as e:
        raise _unavailable(e)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=f"unknown portfolio or snapshot: {e.args[0]}")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/counterfactual", response_model=scenarios.CounterfactualResponse)
def counterfactual(body: CounterfactualBody) -> scenarios.CounterfactualResponse:
    try:
        return scenarios.counterfactual(body.portfolio_id, body.forced)
    except ServiceUnavailable as e:
        raise _unavailable(e)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=f"unknown portfolio or snapshot: {e.args[0]}")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except scenarios.CheckFailed as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/stress", response_model=stress_mod.StressResponse)
def stress(body: StressBody) -> stress_mod.StressResponse:
    try:
        return stress_mod.stress(body.portfolio_id, body.cost_scenario, body.msba_rate)
    except ServiceUnavailable as e:
        raise _unavailable(e)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=f"unknown portfolio or snapshot: {e.args[0]}")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except scenarios.CheckFailed as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/calculations/{calc_id}", response_model=CalculationRecord)
def calculation(calc_id: str) -> CalculationRecord:
    try:
        return calculations.get(calc_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no calculation {calc_id}")

"""Generate contract-shaped JSON fixtures from the organizers' real data.

Usage (from repo root):
    GROKATHON_DATA=/path/to/Grokathon/data/schools python tools/make_fixtures.py

Every fixture validates against backend/app/contracts.py. Values come from
schools.sqlite except where fixtures/README.md says "illustrative".
Fixtures are for mocks only: the UI must show a MOCK badge when using them.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.contracts import (  # noqa: E402
    COST_RANGE,
    BuildingProfile,
    CalculationRecord,
    CostLine,
    CostScenario,
    EvidenceRecord,
    ExistingCommitment,
    InvestmentOption,
    Label,
    OptionKind,
    OverrideProposal,
    PlanningSnapshot,
    PortfolioRequest,
    PortfolioResult,
    PublicConcern,
    ScenarioComparison,
    ScopeChange,
    Selection,
    SolverStatus,
    SystemCondition,
    SystemLine,
    TicketSignal,
)

from app.data import list_commitments  # noqa: E402
from app.evidence.quality import data_quality_flags  # noqa: E402

DATA = Path(os.environ.get("GROKATHON_DATA", ""))
DB = DATA / "schools.sqlite"
OUT = ROOT / "fixtures"
CASES = ["BPS-123", "BPS-124", "BPS-049", "BPS-058", "BPS-101"]
OPTION_NAMES = {
    "Repair: Poor/Critical systems only": OptionKind.REPAIR,
    "Renovate in place": OptionKind.RENOVATE,
    "Addition / renovation": OptionKind.ADD_RENOVATE,
    "Replace (new building)": OptionKind.REPLACE,
}
T0 = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)


def f(x):
    try:
        return None if x in (None, "") else float(x)
    except ValueError:
        return None


def i(x):
    v = f(x)
    return None if v is None else int(v)


def q(c, sql, *a):
    return c.execute(sql, a).fetchall()


def profile(c, bid: str) -> BuildingProfile:
    b = q(c, """SELECT b.SCHOOL_NAME_BUILDBPS, b.NEIGHBORHOOD, b.YEAR_BUILT, b.TOTAL_GSF, b.ENROLLMENT_SY2026,
                b.LOW_INCOME_PCT_SY2026, a.DESIGN_CAPACITY_SIM, a.BUILDING_STATUS_SIM, b.DESE_SCHOOL_CODE, b.LAT, b.LON
                FROM derived_school_buildings b JOIN simulated_building_attributes a USING(BUILDING_ID)
                WHERE BUILDING_ID=?""", bid)[0]
    enroll, cap = i(b[4]), i(b[6])
    shares = [r[0] for r in q(c, "SELECT BUILDING_ID FROM derived_school_buildings WHERE DESE_SCHOOL_CODE=? AND BUILDING_ID<>?", b[8], bid)] if b[8] else []
    bb = q(c, 'SELECT SMMA_FA_Boilers, SMMA_FA_Heating_Distribution_Systems, SMMA_FA_Roof_Membrane, '
              'SMMA_FA_Overall_Building_Condition FROM "public_schools_buildbps_2015-16" WHERE SMMA_Identifier=?',
           bid.replace("BPS-", ""))
    buildbps = dict(zip(["boilers", "heating_distribution", "roof_membrane", "overall_building"], bb[0])) if bb else {}
    systems = [
        SystemCondition(system=r[0], system_group=r[1], condition=i(r[2]), condition_label=r[3], installed=i(r[4]),
                        expected_life_yrs=i(r[5]), deficiency=r[6] or None, repair_cost_usd=f(r[7]),
                        replacement_cost_usd=f(r[8]), urgency=r[9] or None, assessed_by=r[10])
        for r in q(c, """SELECT SYSTEM, SYSTEM_GROUP, CONDITION_1_TO_5, CONDITION_LABEL, INSTALL_OR_LAST_REPLACED,
                         EXPECTED_LIFE_YRS, DEFICIENCY, REPAIR_COST_USD, REPLACEMENT_COST_USD, URGENCY, ASSESSED_BY
                         FROM simulated_building_systems WHERE BUILDING_ID=? ORDER BY SYSTEM_GROUP, SYSTEM""", bid)
    ]
    sig = [
        TicketSignal(pattern=r[0], trade=r[1], count=r[2], emergency_count=r[3], first_opened=r[4], last_opened=r[5],
                     example_ids=r[6].split(",")[:3])
        for r in q(c, """SELECT DESCRIPTION, TRADE, COUNT(*), SUM(PRIORITY='Emergency'), MIN(DATE_OPENED), MAX(DATE_OPENED),
                         GROUP_CONCAT(WORK_ORDER_ID) FROM simulated_work_orders WHERE BUILDING_ID=?
                         GROUP BY DESCRIPTION, TRADE ORDER BY COUNT(*) DESC LIMIT 8""", bid)
    ]
    emerg = q(c, "SELECT COUNT(*) FROM simulated_work_orders WHERE BUILDING_ID=? AND PRIORITY='Emergency'", bid)[0][0]
    return BuildingProfile(
        building_id=bid, name=b[0], neighborhood=b[1], year_built=i(b[2]), total_gsf=f(b[3]), status=b[7],
        enrollment_sy2026=enroll, design_capacity=cap,
        utilization=round(enroll / cap, 3) if enroll and cap else None, low_income_pct=f(b[5]),
        shares_enrollment_with=shares, buildbps_2015=buildbps, systems=systems, ticket_signals=sig,
        emergency_tickets_total=emerg,
        lat=f(b[9]), lon=f(b[10]),
        labels={"enrollment_sy2026": Label.PUBLIC, "low_income_pct": Label.PUBLIC, "buildbps_2015": Label.PUBLIC,
                "design_capacity": Label.SIMULATED, "status": Label.SIMULATED, "utilization": Label.DERIVED,
                "systems": Label.SIMULATED, "ticket_signals": Label.SIMULATED,
                "lat": Label.PUBLIC, "lon": Label.PUBLIC},
    )


def repair_option(c, bid: str, overrides: dict[str, tuple[int, CostLine, str]] | None = None) -> InvestmentOption:
    """Bottom-up repair option. overrides: system -> (condition, cost_line, override_id)."""
    overrides = overrides or {}
    lines, total = [], 0.0
    for s, cnd, rc, rpc in q(c, "SELECT SYSTEM, CONDITION_1_TO_5, REPAIR_COST_USD, REPLACEMENT_COST_USD "
                                "FROM simulated_building_systems WHERE BUILDING_ID=? ORDER BY SYSTEM", bid):
        cnd, line, oid = i(cnd), CostLine.REPAIR, None
        if s in overrides:
            cnd, line, oid = overrides[s]
        cost = f(rpc) if line == CostLine.REPLACEMENT else f(rc)
        total += cost or 0.0
        lines.append(SystemLine(system=s, condition=cnd, in_scope=(cnd or 0) >= 4, cost_line=line, cost_usd=cost, override_id=oid))
    return InvestmentOption(
        building_id=bid, option=OptionKind.REPAIR, scope_systems=[l.system for l in lines if l.in_scope], lines=lines,
        cost_low=round(total * COST_RANGE[CostScenario.LOW]), cost_mid=round(total * COST_RANGE[CostScenario.MID]),
        cost_high=round(total * COST_RANGE[CostScenario.HIGH]),
        cost_basis="Sum of every system's cost line x 0.9/1.125/1.35 (reproduces the organizers' repair option)",
        coverage_assumption="Fixes systems at condition 4-5 (ASSUMPTION)",
    )


def table_options(c, bid: str) -> list[InvestmentOption]:
    out = []
    for name, lo, hi in q(c, "SELECT OPTION, COST_LOW_USD, COST_HIGH_USD FROM simulated_cost_options WHERE BUILDING_ID=?", bid):
        kind = OPTION_NAMES[name]
        if kind == OptionKind.REPAIR:
            continue
        lo, hi = f(lo), f(hi)
        cov = 3 if kind == OptionKind.RENOVATE else 1
        scope = [r[0] for r in q(c, "SELECT SYSTEM FROM simulated_building_systems WHERE BUILDING_ID=? AND CAST(CONDITION_1_TO_5 AS INT)>=?", bid, cov)]
        out.append(InvestmentOption(building_id=bid, option=kind, scope_systems=scope, cost_low=lo, cost_mid=(lo + hi) / 2,
                                    cost_high=hi, cost_basis="Organizers' assumed 2026 $/sf range (SIMULATED)",
                                    coverage_assumption=f"Fixes systems at condition {cov}-5 (ASSUMPTION)"))
    return out


def dump(name: str, obj) -> None:
    if isinstance(obj, list):
        data = [o.model_dump(mode="json") for o in obj]
    else:
        data = obj.model_dump(mode="json")
    (OUT / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("wrote", name)


def main() -> None:
    if not DB.exists():
        sys.exit(f"schools.sqlite not found under GROKATHON_DATA={DATA!s}")
    OUT.mkdir(exist_ok=True)
    c = sqlite3.connect(DB)

    dump("building_profiles.json", [profile(c, b) for b in CASES])
    dump("data_quality_BPS-123.json", data_quality_flags("BPS-123"))
    dump("existing_commitments_fy27.json", [ExistingCommitment(**row) for row in list_commitments()])

    dump("public_concerns.json", [PublicConcern(
        id="pc-quincy-heat", building_id="BPS-123",
        text='Parents: classrooms on floors 2-3 cold all winter while floor 1 is overheated; "the boiler must be broken again"; asked for boiler replacement before next winter.',
        meeting_dates=["2025-01-15", "2025-11-19", "2026-01-21", "2026-02-11", "2026-11-18"], times_raised=5,
        source_ids=[f"facilities_subcommittee_{d}.pdf" for d in ["2025-01-15", "2025-11-19", "2026-01-21", "2026-02-11", "2026-11-18"]],
    )])

    boiler = q(c, "SELECT SYSTEM, CONDITION_1_TO_5, INSTALL_OR_LAST_REPLACED, ASSESSED_BY FROM simulated_building_systems "
                  "WHERE BUILDING_ID='BPS-124' AND SYSTEM LIKE 'Boiler%'")[0]
    fails = q(c, "SELECT COUNT(*), GROUP_CONCAT(WORK_ORDER_ID) FROM simulated_work_orders WHERE BUILDING_ID='BPS-124' AND TRADE='HVAC' "
                 "AND (DESCRIPTION LIKE '%oiler%down%' OR DESCRIPTION LIKE 'No heat building-wide%' OR DESCRIPTION LIKE '%flame failure%' OR DESCRIPTION LIKE '%lockout%')")[0]
    ev = [
        EvidenceRecord(id="ev-tb-boiler-rating", building_id="BPS-124", system=boiler[0], source_type="system_table",
                       source_id="simulated_building_systems", page_or_key=f"BPS-124/{boiler[0]}", field="CONDITION_1_TO_5",
                       value=str(boiler[1]), observed_date="2024", excerpt=f"Rated {boiler[1]} (Good), installed {boiler[2]}, {boiler[3]}",
                       label=Label.SIMULATED),
        EvidenceRecord(id="ev-tb-boiler-tickets", building_id="BPS-124", system=boiler[0], source_type="work_order",
                       source_id="simulated_work_orders", page_or_key=",".join(fails[1].split(",")[:5]), field="count",
                       value=str(fails[0]), excerpt=f"{fails[0]} boiler-failure tickets (down, no heat, flame failure, lockout)",
                       label=Label.SIMULATED),
        EvidenceRecord(id="ev-tb-buildbps-2015", building_id="BPS-124", system=boiler[0], source_type="buildbps_2015",
                       source_id="public_schools_buildbps_2015-16", page_or_key="SMMA_Identifier=124", field="SMMA_FA_Boilers",
                       value="Moderate", observed_date="2015", excerpt="BuildBPS 2015 boilers: Moderate", label=Label.PUBLIC),
        EvidenceRecord(id="ev-tb-minutes", building_id="BPS-124", system=boiler[0], source_type="minutes_pdf",
                       source_id="facilities_subcommittee_2026-01-21.pdf", page_or_key="p1", field="staff report",
                       excerpt="third winter with boiler outages at the building", label=Label.SIMULATED),
    ]
    dump("evidence_techboston.json", ev)

    ovr = OverrideProposal(
        id="ovr-tb-boiler", building_id="BPS-124", system=boiler[0], field="condition", original=str(boiler[1]), proposed="5",
        proposed_condition=5, proposed_cost_line=CostLine.REPLACEMENT, evidence_ids=[e.id for e in ev],
        reason="Rated Good, but repeated boiler-failure tickets and three winters of outages indicate the plant is failing.",
        uncertainty="Tickets are a signal, not an engineering rating; staff should confirm with an inspection.",
    )
    dump("override_proposal_techboston.json", ovr)
    accepted = ovr.model_copy(update={"status": "accepted", "reviewer": "Facilities planner (demo)",
                                      "review_reason": "Outage history matches; schedule inspection.", "reviewed_at": T0})
    dump("override_accepted_techboston.json", accepted)

    raw_snap = PlanningSnapshot(id="snap-raw", created_at=T0, note="Original records, no overrides")
    rev_snap = PlanningSnapshot(id="snap-rev-1", parent_id="snap-raw", accepted_override_ids=[ovr.id], created_at=T0)
    dump("snapshots.json", [raw_snap, rev_snap])

    raw_opt = repair_option(c, "BPS-124")
    rev_opt = repair_option(c, "BPS-124", {boiler[0]: (5, CostLine.REPLACEMENT, ovr.id)})
    dump("investment_options_BPS-124_raw.json", [raw_opt] + table_options(c, "BPS-124"))
    dump("investment_options_BPS-124_corrected.json", [rev_opt] + table_options(c, "BPS-124"))

    before = next(l for l in raw_opt.lines if l.system == boiler[0])
    after = next(l for l in rev_opt.lines if l.system == boiler[0])
    d = after.cost_usd - before.cost_usd
    sc = ScopeChange(building_id="BPS-124", system=boiler[0], included_before=before.in_scope, included_after=after.in_scope,
                     cost_line_before=before.cost_line, cost_line_after=after.cost_line, delta_line_usd=d,
                     delta_low_usd=d * COST_RANGE[CostScenario.LOW], delta_mid_usd=d * COST_RANGE[CostScenario.MID],
                     delta_high_usd=d * COST_RANGE[CostScenario.HIGH], override_id=ovr.id)
    dump("scenario_comparison_techboston.json", ScenarioComparison(
        base_id="pf-raw", alt_id="pf-rev", added=[], removed=[], scope_changes=[sc],
        cost_delta_usd=sc.delta_mid_usd, benefit_delta=3.0))

    dump("calculation_record_techboston_delta.json", CalculationRecord(
        id="calc-tb-boiler-delta", value=d, unit="USD", formula="REPLACEMENT_COST_USD - REPAIR_COST_USD",
        inputs={"REPLACEMENT_COST_USD": after.cost_usd, "REPAIR_COST_USD": before.cost_usd},
        source_ids=["simulated_building_systems:BPS-124/" + boiler[0]], assumptions=["Accepted override ovr-tb-boiler: replace"],
        snapshot_id="snap-rev-1", verified=True))

    # Illustrative portfolio (NOT solver output): real option costs, made-up selection.
    sel = []
    for bid in ["BPS-123", "BPS-124", "BPS-049"]:
        o = rev_opt if bid == "BPS-124" else repair_option(c, bid)
        sel.append(Selection(building_id=bid, option=OptionKind.REPAIR, cost_usd=o.cost_mid, benefit=float(len(o.scope_systems)),
                             scope_systems=o.scope_systems))
    req = PortfolioRequest(snapshot_id="snap-rev-1", budget_usd=120_000_000, weights={"severity": 1.0, "life_safety": 2.0, "hvac": 1.5})
    dump("portfolio_result_illustrative.json", PortfolioResult(
        id="pf-rev", request=req, solver_status=SolverStatus.OPTIMAL, selected=sel, deferred_building_ids=["BPS-058", "BPS-101"],
        spend_usd=sum(s.cost_usd for s in sel), benefit=sum(s.benefit for s in sel),
        needs_covered=sum(len(s.scope_systems) for s in sel), needs_deferred=0))


if __name__ == "__main__":
    main()

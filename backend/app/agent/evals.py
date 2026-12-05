"""AI evaluation suites behind GET /api/eval (P3-B).

Every suite runs on the real data at request time (cached briefly) and reports
passed / total, the sample, and each failure. Nothing here is a canned number.
Optimizer and demo-case suites come from lane 2 (`app.optimizer.eval_suites`) when present.
"""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel

from app.agent import grounding


class Suite(BaseModel):
    name: str
    description: str
    passed: int
    total: int
    failures: list[Any] = []
    sample: Optional[str] = None
    measured_at: datetime
    error: Optional[str] = None
    owner: str = "lane-3"


class EvalReport(BaseModel):
    suites: list[Suite]
    measured_at: datetime
    seconds: float
    note: str = ("Real results computed on the organizers' data at measured_at. "
                 "Template drafts are deterministic; live model drafts are counted only when they actually ran. "
                 "Results are cached up to 15 minutes; ?refresh=true re-runs, ?quick=true uses smaller lane-2 samples.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Live model drafts seen since start-up (recorded by routes_drafts)
# ---------------------------------------------------------------------------

_LIVE: list[dict[str, Any]] = []
_LIVE_LOCK = threading.Lock()


def record_live_draft(result: Any) -> None:
    """Record a draft that actually called the model (grounded or not)."""
    with _LIVE_LOCK:
        _LIVE.append({
            "run_id": result.run_id, "kind": result.kind, "concern_id": result.concern_id,
            "used_model_text": result.mode == "grok_api", "grounded": bool(result.numbers_checked),
            "note": result.note,
        })


# ---------------------------------------------------------------------------
# Suites
# ---------------------------------------------------------------------------


def suite_extraction() -> list[Suite]:
    from app.extraction.scoring import score_extraction

    out: list[Suite] = []
    scores = score_extraction()
    for firm, s in scores.items():
        out.append(Suite(
            name=f"pdf_extraction_rows_firm_{firm}",
            description=f"System rows read from firm {firm} reports ({s.scale}) and matched to table systems.",
            passed=s.rows_matched, total=s.rows_expected,
            failures=[d for d in s.disagreements if d.get("field") == "system"],
            sample=f"{s.reports} reports x 18 systems", measured_at=_now(),
        ))
        if s.condition_comparable:
            out.append(Suite(
                name=f"pdf_condition_vs_table_firm_{firm}",
                description=(f"Firm {firm} printed rating mapped to the 1-5 scale agrees with simulated_building_systems. "
                             "Disagreements are listed: each is either an extraction error or a real document conflict."),
                passed=s.conditions_agree, total=s.conditions_compared,
                failures=[d for d in s.disagreements if d.get("field") == "condition"],
                sample=f"{s.conditions_compared} rated rows", measured_at=_now(),
            ))
        else:
            out.append(Suite(
                name=f"pdf_condition_vs_table_firm_{firm}",
                description=f"Firm {firm} prints {s.scale}, not a condition rating: not compared (by design).",
                passed=0, total=0, sample="not applicable", measured_at=_now(),
            ))
        if s.installed_compared:
            out.append(Suite(
                name=f"pdf_installed_year_vs_table_firm_{firm}",
                description=f"Firm {firm} install year (printed, or visit year minus age) within 1 year of the table.",
                passed=s.installed_agree, total=s.installed_compared,
                failures=[d for d in s.disagreements if d.get("field") == "installed"],
                sample=f"{s.installed_compared} rows with both years", measured_at=_now(),
            ))
    return out


def suite_conflicts() -> Suite:
    """Expected document conflicts (from CLAUDE.md demo cases) surface; nothing else does."""
    from app.extraction.evidence import buildings_with_reports, compare_to_table

    expected = {("BPS-049", "Roof", "condition"), ("BPS-049", "Roof", "installed")}
    found = set()
    for b in buildings_with_reports():
        for d in compare_to_table(b).discrepancies:
            found.add((d.building_id, d.system, d.field))
    failures = [{"missed": list(x)} for x in sorted(expected - found)] + \
               [{"unexpected": list(x)} for x in sorted(found - expected)]
    n = len(buildings_with_reports())
    return Suite(
        name="pdf_vs_table_conflicts",
        description="Consultant-PDF vs system-table discrepancies: the known BLA roof conflict is found and no other is raised.",
        passed=len(expected & found) + (1 if not (found - expected) else 0), total=len(expected) + 1,
        failures=failures, sample=f"{n} consultant reports", measured_at=_now(),
    )


def suite_draft_grounding() -> list[Suite]:
    """Every building-tied concern x {family, committee}: template draft is fully grounded.
    Every concern not tied to one building: the draft abstains."""
    from app.agent.drafts import DraftRequest, draft
    from app.data import list_public_concerns

    concerns = list_public_concerns()
    grounded_fail, abst_fail = [], []
    g_total = a_total = g_pass = a_pass = 0
    for c in concerns:
        for kind in ("family", "committee"):
            r = asyncio.run(draft(DraftRequest(kind=kind, concern_id=c.id, mode="manual")))
            if c.building_id:
                g_total += 1
                ok = r.numbers_checked and not r.abstained and r.citations and "staff-reviewed" in (r.text or "")
                if ok:
                    g_pass += 1
                else:
                    grounded_fail.append({"concern_id": c.id, "kind": kind, "status": r.status,
                                          "grounding": r.grounding.model_dump() if r.grounding else None,
                                          "abstain_reason": r.abstain_reason})
            else:
                a_total += 1
                if r.abstained and r.text is None:
                    a_pass += 1
                else:
                    abst_fail.append({"concern_id": c.id, "kind": kind, "status": r.status})
    # Breadth: every building with a consultant report x each district-wide concern's wording.
    from app.extraction.evidence import buildings_with_reports

    questions = [c.text for c in concerns if not c.building_id]
    x_pass = x_total = x_abst = 0
    x_fail = []
    for i, b in enumerate(buildings_with_reports()):
        for j, q in enumerate(questions):
            kind = "family" if (i + j) % 2 == 0 else "committee"
            r = asyncio.run(draft(DraftRequest(kind=kind, building_id=b, question=q, mode="manual")))
            if r.abstained:
                x_abst += 1
                continue
            x_total += 1
            if r.numbers_checked and r.citations:
                x_pass += 1
            else:
                x_fail.append({"building_id": b, "question": q[:60], "kind": kind,
                               "grounding": r.grounding.model_dump() if r.grounding else None})
    return [
        Suite(name="draft_numbers_grounded_cross_building",
              description="Template drafts for every consultant-report building x each district-wide question: all numbers and citations grounded.",
              passed=x_pass, total=x_total, failures=x_fail,
              sample=f"{x_total} drafts ({x_abst} more abstained: no matching system)", measured_at=_now()),
        Suite(name="draft_numbers_grounded", description="Draft numbers and citations all trace to the fact sheet (template path).",
              passed=g_pass, total=g_total, failures=grounded_fail,
              sample=f"{g_total // 2} building-tied concerns x 2 kinds", measured_at=_now()),
        Suite(name="draft_abstains_without_building", description="Concerns not tied to one building get no AI draft (abstain, staff answer).",
              passed=a_pass, total=a_total, failures=abst_fail,
              sample=f"{a_total // 2} district-wide concerns x 2 kinds", measured_at=_now()),
    ]


#: Hand-written adversarial drafts against a fixed fact set. "ok" = should pass the check.
_GROUNDING_CASES: list[tuple[str, str, bool]] = [
    ("exact numbers, known citation", "We found 53 work orders about uneven heat [ev-a].", True),
    ("altered count", "We found 54 work orders about uneven heat [ev-a].", False),
    ("invented total", "Repairs would cost about $4.2M [ev-a].", False),
    ("computed sum", "Together that is 83 heating tickets [ev-a].", False),
    ("invented percentage", "About 40% of tickets were emergencies [ev-a].", False),
    ("unknown citation", "The boiler is rated 2 [ev-made-up].", False),
    ("rounded money at written precision", "The replacement line is $3.90M [ev-a].", True),
    ("date not in facts", "It was inspected on 2023-05-01 [ev-a].", False),
]
_GROUNDING_FACTS = [{"statement": "53 work orders read uneven heat; 30 read boiler lockout; boiler rated 2; replacement 3904000.",
                     "evidence_ids": ["ev-a"]}]


def suite_grounding_checker() -> Suite:
    failures = []
    passed = 0
    for name, text, should_pass in _GROUNDING_CASES:
        rep = grounding.check(text, _GROUNDING_FACTS, known_ids={"ev-a"})
        if rep.grounded == should_pass:
            passed += 1
        else:
            failures.append({"case": name, "text": text, "expected_grounded": should_pass, "got": rep.model_dump()})
    return Suite(name="grounding_checker_adversarial", description="Hand-written good and bad drafts: the checker passes the good and catches every invented, altered or computed number and unknown citation.",
                 passed=passed, total=len(_GROUNDING_CASES), failures=failures,
                 sample=f"{len(_GROUNDING_CASES)} hand-written cases", measured_at=_now())


def suite_live_drafts() -> Suite:
    with _LIVE_LOCK:
        items = list(_LIVE)
    used = [i for i in items if i["used_model_text"]]
    return Suite(
        name="live_model_drafts_grounded",
        description="Drafts where the model was actually called since the backend started: share whose model text passed grounding (else the template was returned).",
        passed=len(used), total=len(items),
        failures=[i for i in items if not i["used_model_text"]],
        sample=f"{len(items)} live model drafts since start-up" if items else "no live model drafts yet",
        measured_at=_now(),
    )


def _lane2_suites(quick: bool = False) -> list[Suite]:
    try:
        from app.optimizer import eval_suites  # lane 2, optional
    except ImportError:
        return []
    out: list[Suite] = []
    for fn_name in ("solver_suites", "case_suites"):
        fn = getattr(eval_suites, fn_name, None)
        if fn is None:
            continue
        try:
            for s in fn(quick=quick):
                d = dict(s)
                d.setdefault("description", d.get("name", ""))
                d.setdefault("measured_at", _now())
                d["owner"] = "lane-2"
                out.append(Suite.model_validate(d))
        except Exception as e:  # report, never hide
            out.append(Suite(name=f"lane2_{fn_name}", description="lane 2 suite failed to run", passed=0, total=0,
                             measured_at=_now(), error=f"{type(e).__name__}: {e}", owner="lane-2"))
    return out


def _safe(fn, name: str) -> list[Suite]:
    try:
        res = fn()
        return res if isinstance(res, list) else [res]
    except Exception as e:  # report the error as a suite, never a fake pass
        return [Suite(name=name, description="suite failed to run", passed=0, total=0, measured_at=_now(),
                      error=f"{type(e).__name__}: {e}")]


def run_all(quick: bool = False) -> EvalReport:
    t0 = time.monotonic()
    suites: list[Suite] = []
    suites += _safe(suite_extraction, "pdf_extraction")
    suites += _safe(suite_conflicts, "pdf_vs_table_conflicts")
    suites += _safe(suite_grounding_checker, "grounding_checker_adversarial")
    suites += _safe(suite_draft_grounding, "drafts")
    suites += _safe(suite_live_drafts, "live_model_drafts_grounded")
    suites += _lane2_suites(quick)
    return EvalReport(suites=suites, measured_at=_now(), seconds=round(time.monotonic() - t0, 2))


_CACHE: dict[str, Any] = {}
_CACHE_LOCK = threading.Lock()
CACHE_SECONDS = 900   # a full run takes ~30 s on real data


def cached_report(refresh: bool = False, quick: bool = False) -> EvalReport:
    key = "quick" if quick else "full"
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and not refresh and time.monotonic() - hit[1] < CACHE_SECONDS:
            return hit[0]
    report = run_all(quick)
    with _CACHE_LOCK:
        _CACHE[key] = (report, time.monotonic())
    return report

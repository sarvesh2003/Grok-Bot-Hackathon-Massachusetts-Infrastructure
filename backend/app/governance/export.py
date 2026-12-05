"""CSV export of a plan: one row per occupied school, funded or deferred, with labels,
the snapshot and its accepted overrides, and the approval if there is one."""

from __future__ import annotations

import csv
import io

from app.contracts import Label
from app.governance import audit
from app.governance.db import connect
from app.governance.decisions import _portfolio_run, latest_decision
from app.governance.snapshots import accepted_overrides

COLUMNS = [
    "portfolio_id", "snapshot_id", "accepted_override_ids", "solver_status", "budget_usd", "cost_scenario",
    "msba_rate", "building_id", "status", "option", "cost_usd", "cost_label", "benefit", "scope_systems",
    "approved_by", "approved_at", "decision_id",
]


def export_csv(portfolio_id: str, actor: str = "ui") -> str:
    run = _portfolio_run(portfolio_id)
    res, req = run.result, run.result.request
    try:
        ovr_ids = ";".join(o.id for o in accepted_overrides(req.snapshot_id))
    except KeyError:
        ovr_ids = "UNKNOWN SNAPSHOT"
    dec = latest_decision(portfolio_id)
    common = {
        "portfolio_id": res.id, "snapshot_id": req.snapshot_id, "accepted_override_ids": ovr_ids,
        "solver_status": res.solver_status.value, "budget_usd": req.budget_usd,
        "cost_scenario": req.cost_scenario.value, "msba_rate": req.msba_rate,
        "approved_by": dec.approved_by if dec else "NOT APPROVED",
        "approved_at": dec.approved_at.isoformat() if dec else "",
        "decision_id": dec.id if dec else "",
    }
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for s in sorted(res.selected, key=lambda s: s.building_id):
        w.writerow({**common, "building_id": s.building_id, "status": "funded", "option": s.option.value,
                    "cost_usd": s.cost_usd, "cost_label": Label.DERIVED.value, "benefit": s.benefit,
                    "scope_systems": ";".join(s.scope_systems)})
    for b in sorted(res.deferred_building_ids):
        # Missing is not zero: a deferred building has no cost or benefit in this plan.
        w.writerow({**common, "building_id": b, "status": "deferred", "option": "", "cost_usd": "",
                    "cost_label": "", "benefit": "", "scope_systems": ""})
    with connect() as conn:
        audit.record(conn, actor, "plan.export", portfolio_id, snapshot_id=req.snapshot_id)
    return buf.getvalue()

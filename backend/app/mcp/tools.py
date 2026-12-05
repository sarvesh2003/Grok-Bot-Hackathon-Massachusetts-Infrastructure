"""MCP / agent tools.

Every read tool wraps a documented endpoint in docs/API.md, called in-process,
so the agent sees exactly what the UI sees. The only write tool is
`propose_override`, which can only create a `proposed` override.

Deliberately absent: /api/overrides/{id}/review, /api/decisions, POST
/api/snapshots. Approval is a human UI action only.

Data source per call (env MCP_DATA_MODE):
    auto      (default) live endpoint. Only while the data layer itself is down
              (GET /api/buildings not live) does a tool fall back to its contract
              fixture, marked MOCK with the reason. Once real data is live, a missing
              endpoint is an error, so live and mock data are never mixed in one run.
    live      live only; never a fixture
    fixtures  fixtures only (marked MOCK)
Every result says which: {"mode": "LIVE" | "MOCK", ...}. A MOCK result is never
presented as live.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import httpx

from app.contracts import OptionKind
from app.mcp import proposals

MAX_RESULT_CHARS = 30_000
FIXTURES_DIR = Path(os.environ.get("FIXTURES_DIR") or Path(__file__).resolve().parents[3] / "fixtures")


class ToolError(Exception):
    """A tool failed. The message is shown to the model as an error result."""


class NotLive(Exception):
    """The live endpoint is not implemented yet (as opposed to a real error)."""


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Awaitable[Any]]

    def spec_mcp(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "inputSchema": self.input_schema}

    def spec_openai(self) -> dict[str, Any]:
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": self.input_schema}}


def data_mode() -> str:
    m = (os.environ.get("MCP_DATA_MODE") or "auto").lower()
    return m if m in {"auto", "live", "fixtures"} else "auto"


# ---------------------------------------------------------------------------
# Live calls (in-process) and fixtures
# ---------------------------------------------------------------------------


async def _api(method: str, path: str, *, params: Optional[dict] = None, body: Any = None) -> Any:
    from app.api.main import app  # late import: main imports this package's router

    params = {k: v for k, v in (params or {}).items() if v is not None}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://internal", timeout=60.0) as c:
        r = await c.request(method, path, params=params, json=body)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        if (r.status_code == 404 and detail == "Not Found") or r.status_code == 405:
            raise NotLive(f"{method} {path} is not implemented on the backend yet")
        if r.status_code == 503:
            raise NotLive(f"{method} {path} unavailable: {detail}")
        raise ToolError(f"{method} {path} -> HTTP {r.status_code}: {detail}")
    if "json" in r.headers.get("content-type", ""):
        return r.json()
    return r.text


@lru_cache(maxsize=None)
def _fixture(name: str) -> Any:
    path = FIXTURES_DIR / name
    if not path.is_file():
        raise ToolError(f"fixture {name} not found at {FIXTURES_DIR}")
    return json.loads(path.read_text(encoding="utf-8"))


def _mock(data: Any, fixture: str, reason: str, extra_note: Optional[str] = None) -> dict[str, Any]:
    note = ("MOCK: contract fixture, not a live backend result. Generated from the organizers' data by "
            "tools/make_fixtures.py; covers only a few demo buildings.")
    if extra_note:
        note += " " + extra_note
    return {"mode": "MOCK", "fixture": fixture, "mock_reason": reason, "note": note, "data": data}


async def data_layer_live() -> bool:
    """True when real data is being served (GET /api/buildings works)."""
    try:
        await _api("GET", "/api/buildings")
        return True
    except (NotLive, ToolError):
        return False


async def _live_or_fixture(live: Callable[[], Awaitable[Any]], fixture: str,
                           from_fixture: Callable[[Any], Any], extra_note: Optional[str] = None) -> dict[str, Any]:
    mode = data_mode()
    if mode != "fixtures":
        try:
            return {"mode": "LIVE", "data": await live()}
        except NotLive as e:
            if mode == "live" or await data_layer_live():
                raise ToolError(f"{e}. Real data is live, so no mock fixture is substituted.") from e
            reason = str(e)
    else:
        reason = "MCP_DATA_MODE=fixtures"
    return _mock(from_fixture(_fixture(fixture)), fixture, reason, extra_note)


def _req(args: dict[str, Any], key: str) -> Any:
    v = args.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        raise ToolError(f"missing required argument: {key}")
    return v


def _building_id(args: dict[str, Any], key: str = "building_id") -> str:
    v = str(_req(args, key)).strip().upper()
    if not v.startswith("BPS-"):
        raise ToolError(f"{key} must look like BPS-123")
    return v


def _opt_bid(args: dict[str, Any]) -> Optional[str]:
    return _building_id(args) if args.get("building_id") else None


def _not_in_fixture(what: str) -> ToolError:
    return ToolError(f"{what} is not in the fixture set, and the live endpoint is not available yet")


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

_LIST_FIELDS = ("building_id", "name", "neighborhood", "status", "year_built", "enrollment_sy2026",
                "design_capacity", "utilization", "low_income_pct", "emergency_tickets_total", "labels")


async def list_buildings(args: dict[str, Any]) -> Any:
    q = (args.get("name_contains") or "").lower()

    def shape(rows):
        out = [{k: r.get(k) for k in _LIST_FIELDS} for r in rows if q in (r.get("name") or "").lower()]
        return {"count": len(out), "buildings": out}

    return await _live_or_fixture(lambda: _api_shape("GET", "/api/buildings", shape),
                                  "building_profiles.json", shape)


async def _api_shape(method: str, path: str, shape: Callable[[Any], Any], **kw) -> Any:
    return shape(await _api(method, path, **kw))


async def get_building_profile(args: dict[str, Any]) -> Any:
    bid = _building_id(args)

    def pick(rows):
        for r in rows:
            if r.get("building_id") == bid:
                return r
        raise _not_in_fixture(f"building {bid}")

    return await _live_or_fixture(lambda: _api("GET", f"/api/buildings/{bid}"), "building_profiles.json", pick)


async def get_public_concerns(args: dict[str, Any]) -> Any:
    bid = _opt_bid(args)

    def filt(rows):
        return [r for r in rows if bid is None or r.get("building_id") == bid]

    return await _live_or_fixture(lambda: _api_shape("GET", "/api/concerns", filt), "public_concerns.json", filt)


async def get_evidence(args: dict[str, Any]) -> Any:
    bid, system = _building_id(args), args.get("system")

    def filt(rows):
        out = [r for r in rows if r.get("building_id") == bid
               and (not system or system.lower() in (r.get("system") or "").lower())]
        if not out:
            raise _not_in_fixture(f"evidence for {bid}" + (f" / {system}" if system else ""))
        return out

    async def live():
        rows = await _api("GET", "/api/evidence", params={"building_id": bid, "system": system})
        if rows or not system:
            return rows
        # Forgiving system match ("Boiler" -> "Boiler / heating plant"); exact names come from the profile.
        everything = await _api("GET", "/api/evidence", params={"building_id": bid})
        hits = [r for r in everything if system.lower() in (r.get("system") or "").lower()]
        if hits:
            return hits
        names = sorted({r.get("system") for r in everything if r.get("system")})
        raise ToolError(f"no evidence for system {system!r} at {bid}; systems with evidence: {names}")

    return await _live_or_fixture(live, "evidence_techboston.json", filt)


async def find_conflicts(args: dict[str, Any]) -> Any:
    bid = _opt_bid(args)

    def filt(obj):
        rows = obj if isinstance(obj, list) else [obj]
        return [r for r in rows if bid is None or r.get("building_id") == bid]

    return await _live_or_fixture(lambda: _api("GET", "/api/conflicts", params={"building_id": bid}),
                                  "override_proposal_techboston.json", filt,
                                  "The fixture holds only the TechBoston boiler proposal.")


async def list_snapshots(args: dict[str, Any]) -> Any:
    return await _live_or_fixture(lambda: _api("GET", "/api/snapshots"), "snapshots.json", lambda d: d)


async def get_options(args: dict[str, Any]) -> Any:
    snap, bid = str(_req(args, "snapshot_id")), _opt_bid(args)
    fixture = {"snap-raw": "investment_options_BPS-124_raw.json",
               "snap-rev-1": "investment_options_BPS-124_corrected.json"}.get(snap, "investment_options_BPS-124_raw.json")

    def filt(rows):
        if snap not in {"snap-raw", "snap-rev-1"}:
            raise _not_in_fixture(f"snapshot {snap}")
        out = [r for r in rows if bid is None or r.get("building_id") == bid]
        if not out:
            raise _not_in_fixture(f"options for {bid}")
        return out

    return await _live_or_fixture(
        lambda: _api("GET", "/api/options", params={"snapshot_id": snap, "building_id": bid}), fixture, filt)


async def optimize_portfolio(args: dict[str, Any]) -> Any:
    body = {k: args[k] for k in ("snapshot_id", "budget_usd", "weights", "cost_scenario") if k in args}
    _req(body, "snapshot_id")
    body.setdefault("weights", {})
    return await _live_or_fixture(
        lambda: _api("POST", "/api/portfolio", body=body), "portfolio_result_illustrative.json", lambda d: d,
        "ILLUSTRATIVE: real option costs, but the selection is NOT solver output and ignores your inputs.")


async def compare_portfolios(args: dict[str, Any]) -> Any:
    body = {"base_id": _req(args, "base_id"), "alt_id": _req(args, "alt_id")}
    return await _live_or_fixture(lambda: _api("POST", "/api/compare", body=body),
                                  "scenario_comparison_techboston.json", lambda d: d,
                                  "Fixed TechBoston raw-vs-corrected comparison; ignores the ids you passed.")


async def counterfactual(args: dict[str, Any]) -> Any:
    forced = _req(args, "forced")
    pairs = []
    for item in forced:
        if isinstance(item, dict):
            bid, opt = item.get("building_id"), item.get("option")
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            bid, opt = item
        else:
            bid, opt = None, None
        if not bid or opt not in {o.value for o in OptionKind}:
            raise ToolError(f"bad forced item {item!r}: need building_id and option in {[o.value for o in OptionKind]}")
        pairs.append([str(bid).upper(), opt])
    body = {"portfolio_id": _req(args, "portfolio_id"), "forced": pairs}
    try:
        return {"mode": "LIVE", "data": await _api("POST", "/api/counterfactual", body=body)}
    except NotLive as e:
        raise ToolError(f"{e}. No fixture exists for counterfactuals; this needs the live optimizer.") from e


async def get_calculation(args: dict[str, Any]) -> Any:
    cid = str(_req(args, "calculation_id"))

    def pick(d):
        if d.get("id") != cid:
            raise _not_in_fixture(f"calculation {cid} (fixture has {d.get('id')})")
        return d

    return await _live_or_fixture(lambda: _api("GET", f"/api/calculations/{cid}"),
                                  "calculation_record_techboston_delta.json", pick)


async def check_existing_projects(args: dict[str, Any]) -> Any:
    """Capital-plan commitments at or near a building (Person 1's commitments module)."""
    bid = _building_id(args)
    note = ("FY27 capital plan (PUBLIC); building match is DERIVED. A budget with budget_is_program_total=true "
            "is one program budget repeated on every school row it covers: never add it to a building total.")
    try:
        rows = await _api("GET", "/api/commitments", params={"building_id": bid})
        return {"mode": "LIVE", "data": {"commitments": rows}, "note": note}
    except NotLive:
        pass  # endpoint not mounted yet: read the same rows through Person 1's data module
    from app.data import building_commitment_summary, list_commitments
    try:
        rows = list_commitments(bid)
        summary = building_commitment_summary(bid)
    except Exception as e:  # data unavailable: report, never fabricate
        raise ToolError(f"commitments unavailable: {type(e).__name__}: {e}") from e
    return {"mode": "LIVE", "data": {"commitments": rows, "summary": summary}, "note": note}


async def propose_override(args: dict[str, Any]) -> Any:
    try:
        p = proposals.propose(
            building_id=_building_id(args),
            system=str(_req(args, "system")),
            field=str(_req(args, "field")),
            reason=str(_req(args, "reason")),
            uncertainty=str(_req(args, "uncertainty")),
            evidence_ids=list(_req(args, "evidence_ids")),
            original=args.get("original"),
            proposed=args.get("proposed"),
            proposed_condition=args.get("proposed_condition"),
            proposed_cost_line=args.get("proposed_cost_line"),
            escalate=bool(args.get("escalate")),
        )
    except (proposals.ProposalError, ValueError) as e:
        raise ToolError(str(e)) from e
    return {"mode": "LIVE", "data": p.model_dump(mode="json"),
            "note": f"Recorded as {p.status.value.upper()}. Only a staff member can accept, reject or defer it in the UI."}


async def backend_status(args: dict[str, Any]) -> Any:
    from app.api.main import app

    # app.routes hides included routers in newer FastAPI; the OpenAPI schema lists every mounted path.
    paths = sorted(p for p in app.openapi().get("paths", {}) if p.startswith("/api") and p != "/api/mcp")
    live = await data_layer_live()
    mode = data_mode()
    mock_possible = mode == "fixtures" or (mode == "auto" and not live)
    return {"mode": "LIVE", "data": {
        "real_data_live": live,
        "mock_fallback_active": mock_possible,
        "meaning": ("Real organizer data is being served; tools never substitute mock fixtures."
                    if not mock_possible else
                    "Real data is NOT available; tools may return fixtures marked mode MOCK."),
        "mounted_api_routes": paths,
    }}


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_BID = {"type": "string", "description": "Building ID, e.g. BPS-124", "pattern": "^BPS-[0-9]+$"}

TOOLS: list[Tool] = [
    Tool("backend_status",
         "Which SchoolImpact+ endpoints are live and whether tools may fall back to MOCK fixtures.",
         {"type": "object", "properties": {}}, backend_status),
    Tool("list_buildings",
         "List Boston Public Schools buildings (summary fields with PUBLIC/DERIVED/SIMULATED labels). "
         "Use name_contains to find a building ID by name.",
         {"type": "object", "properties": {"name_contains": {"type": "string"}}}, list_buildings),
    Tool("get_building_profile",
         "Full profile of one building: system conditions (1-5, 5 = Critical), work-order ticket patterns, "
         "enrollment vs capacity, BuildBPS 2015 ratings. Every value carries its source label.",
         {"type": "object", "properties": {"building_id": _BID}, "required": ["building_id"]}, get_building_profile),
    Tool("get_public_concerns",
         "Questions and complaints raised in school committee meeting minutes, with how many times each was raised.",
         {"type": "object", "properties": {"building_id": _BID}}, get_public_concerns),
    Tool("get_evidence",
         "Cited evidence records (system table, work orders, consultant PDFs, BuildBPS 2015, minutes) for a "
         "building, optionally one system. Use the returned ids as citations.",
         {"type": "object", "properties": {"building_id": _BID, "system": {"type": "string"}},
          "required": ["building_id"]}, get_evidence),
    Tool("find_conflicts",
         "Deterministic conflict check across sources. Returns override proposals (status proposed) and "
         "escalations a person must resolve.",
         {"type": "object", "properties": {"building_id": _BID}}, find_conflicts),
    Tool("list_snapshots", "Versioned planning snapshots (raw inputs plus accepted overrides).",
         {"type": "object", "properties": {}}, list_snapshots),
    Tool("get_options",
         "Investment options (repair / renovate / add_renovate / replace) for a snapshot, with low/mid/high "
         "costs built bottom-up from system rows.",
         {"type": "object", "properties": {"snapshot_id": {"type": "string"}, "building_id": _BID},
          "required": ["snapshot_id"]}, get_options),
    Tool("optimize_portfolio",
         "Run the deterministic MILP capital plan on a snapshot. Returns funded and deferred work and solver status.",
         {"type": "object", "properties": {
             "snapshot_id": {"type": "string"},
             "budget_usd": {"type": "number"},
             "weights": {"type": "object", "description": "policy weights: severity, life_safety, hvac",
                         "additionalProperties": {"type": "number"}},
             "cost_scenario": {"type": "string", "enum": ["low", "mid", "high"]}},
          "required": ["snapshot_id"]}, optimize_portfolio),
    Tool("compare_portfolios",
         "Compare two portfolio results: added, removed and scope changes inside buildings funded in both.",
         {"type": "object", "properties": {"base_id": {"type": "string"}, "alt_id": {"type": "string"}},
          "required": ["base_id", "alt_id"]}, compare_portfolios),
    Tool("counterfactual",
         "'Why not our school?': force buildings/options into a portfolio, re-solve, and show what is displaced.",
         {"type": "object", "properties": {
             "portfolio_id": {"type": "string"},
             "forced": {"type": "array", "items": {"type": "object", "properties": {
                 "building_id": _BID, "option": {"type": "string", "enum": [o.value for o in OptionKind]}},
                 "required": ["building_id", "option"]}}},
          "required": ["portfolio_id", "forced"]}, counterfactual),
    Tool("check_existing_projects",
         "Projects already in the FY27 capital plan at or near a building (avoid funding work twice). "
         "Program budgets repeated across schools are flagged and must never be summed per building.",
         {"type": "object", "properties": {"building_id": _BID}, "required": ["building_id"]},
         check_existing_projects),
    Tool("get_calculation", "Formula, inputs, sources and assumptions behind a computed number.",
         {"type": "object", "properties": {"calculation_id": {"type": "string"}}, "required": ["calculation_id"]},
         get_calculation),
    Tool("propose_override",
         "Propose a correction to one planning input, citing evidence ids, for staff review. With escalate=true it "
         "records an ESCALATED conflict instead (sources disagree and staff must resolve which is right). "
         "You cannot accept, reject or approve anything.",
         {"type": "object", "properties": {
             "building_id": _BID,
             "system": {"type": "string", "description": "system name exactly as in the profile, e.g. Boiler"},
             "field": {"type": "string", "enum": ["condition", "cost_line"]},
             "original": {"type": "string", "description": "the current value as published"},
             "proposed": {"type": "string"},
             "proposed_condition": {"type": "integer", "minimum": 1, "maximum": 5},
             "proposed_cost_line": {"type": "string", "enum": ["repair", "replacement"]},
             "evidence_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
             "reason": {"type": "string"},
             "uncertainty": {"type": "string", "description": "plain words: what the evidence does not establish"},
             "escalate": {"type": "boolean", "description": "true = record an escalated conflict, not a correction"}},
          "required": ["building_id", "system", "field", "evidence_ids", "reason", "uncertainty"]},
         propose_override),
]

TOOLS_BY_NAME: dict[str, Tool] = {t.name: t for t in TOOLS}
FORBIDDEN = {"review_override", "approve_plan", "create_decision", "accept_override", "create_snapshot"}
assert not FORBIDDEN & set(TOOLS_BY_NAME), "approval tools must never be exposed"


def to_text(result: Any) -> str:
    text = result if isinstance(result, str) else json.dumps(result, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + f"... [truncated: {len(text)} chars; narrow the query]"
    return text


async def call_tool(name: str, args: dict[str, Any]) -> Any:
    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        raise ToolError(f"unknown tool: {name}")
    if not isinstance(args, dict):
        raise ToolError("arguments must be an object")
    return await tool.handler(args)

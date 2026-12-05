"""SchoolImpact+ team tracker.

A tiny coordination board for the team's Claude sessions and humans:
lane status, tasks, and messages. One file, SQLite, shared-token auth.

Env:
  TRACKER_TOKEN  required for every /api and /board call (header X-Token or ?token=)
  DB_PATH        SQLite file (default /data/tracker.db; mount a volume at /data)
"""

from __future__ import annotations

import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

TOKEN = os.environ.get("TRACKER_TOKEN", "")
DB_PATH = os.environ.get("DB_PATH", "/data/tracker.db")
ET = ZoneInfo("America/New_York")

LANES = {
    1: "P1 Akshay: data & evidence",
    2: "P2 Harshul: optimizer",
    3: "P3 Sarvesh: AI & agent",
    4: "P4 Prakash: frontend & demo",
}
SCHEMA_VERSION = 2  # bump to reseed lanes and tasks (messages are kept)

SEED_TASKS = [
    (1, "FastAPI app shell + routers wired (api/main.py)"),
    (1, "SQLite access module + building profiles with labels"),
    (1, "Work-order signals + deterministic find_conflicts"),
    (1, "Verify Quincy / TechBoston / BLA evidence on source records"),
    (1, "Override review, snapshots, decisions, audit persistence"),
    (1, "Existing commitments without double-counting program budgets"),
    (2, "Bottom-up repair options from system rows (111 occupied schools)"),
    (2, "MILP optimize_portfolio + independent result check"),
    (2, "Raw vs corrected comparison with scope_changes[]"),
    (2, "TechBoston: +$3,904,000 boiler scope change on real data"),
    (2, "Counterfactual (force a building/option in)"),
    (2, "Brute-force checks on small instances + timing"),
    (3, "Grok API key working + model interface + call logging"),
    (3, "MCP server; Grok Bot reaches backend on Railway"),
    (3, "Agent loop: investigate concern -> propose cited override"),
    (3, "Family answer + committee brief with citations, numbers checked"),
    (3, "BLA consultant PDF extraction with page citations"),
    (3, "AI eval suite + /api/eval"),
    (4, "Vite/React/TS skeleton + TS types from contracts + MOCK badge"),
    (4, "Evidence & Questions screen + one-at-a-time override review"),
    (4, "Scenario Lab with Scope Changed callout + counterfactual"),
    (4, "Decision Review: sign-off, audit, CSV export, eval tab"),
    (4, "Live API integration; demo script; backup recording by 2:30"),
]

app = FastAPI(title="SchoolImpact+ tracker")


# ---------------------------------------------------------------------------
# DB
# ---------------------------------------------------------------------------


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db() -> None:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS status (
              lane INTEGER PRIMARY KEY, agent TEXT, state TEXT, doing TEXT,
              blocked_on TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS tasks (
              id INTEGER PRIMARY KEY AUTOINCREMENT, lane INTEGER, title TEXT,
              status TEXT DEFAULT 'todo', owner TEXT, note TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS messages (
              id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, recipient TEXT,
              text TEXT, created_at TEXT);
            """
        )
        c.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        row = c.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()
        if not row or int(row[0]) < SCHEMA_VERSION:
            c.execute("DELETE FROM status")
            c.execute("DELETE FROM tasks")
            c.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        if c.execute("SELECT COUNT(*) FROM status").fetchone()[0] == 0:
            for lane in LANES:
                c.execute(
                    "INSERT INTO status VALUES (?,?,?,?,?,?)",
                    (lane, None, "not started", None, None, now()),
                )
        if c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0:
            for lane, title in SEED_TASKS:
                c.execute(
                    "INSERT INTO tasks (lane,title,status,updated_at) VALUES (?,?,?,?)",
                    (lane, title, "todo", now()),
                )


init_db()


def auth(x_token: Optional[str] = Header(default=None), token: Optional[str] = Query(default=None)):
    given = x_token or token or ""
    if not TOKEN or not secrets.compare_digest(given, TOKEN):
        raise HTTPException(401, "Missing or wrong token. Send header X-Token: $TRACKER_TOKEN")


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

State = Literal["working", "blocked", "idle", "done", "not started"]
TaskStatus = Literal["todo", "doing", "blocked", "done", "cut"]


class StatusIn(BaseModel):
    lane: int = Field(ge=1, le=4)
    agent: str = Field(max_length=80)
    state: State
    doing: str = Field(max_length=300)
    blocked_on: Optional[str] = Field(default=None, max_length=300)


class TaskIn(BaseModel):
    lane: int = Field(ge=1, le=4)
    title: str = Field(max_length=200)
    status: TaskStatus = "todo"
    owner: Optional[str] = Field(default=None, max_length=80)


class TaskPatch(BaseModel):
    status: Optional[TaskStatus] = None
    owner: Optional[str] = Field(default=None, max_length=80)
    note: Optional[str] = Field(default=None, max_length=300)


class MessageIn(BaseModel):
    sender: str = Field(max_length=80, description="e.g. 'lane-3' or 'lane-3 (Akshay)'")
    to: str = Field(default="all", max_length=40, description="'all' or 'lane-N'")
    text: str = Field(max_length=2000)


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/state", dependencies=[Depends(auth)])
def state(since: int = 0):
    with db() as c:
        return {
            "lanes": [dict(r) | {"name": LANES[r["lane"]]} for r in c.execute("SELECT * FROM status ORDER BY lane")],
            "tasks": [dict(r) for r in c.execute("SELECT * FROM tasks ORDER BY lane, id")],
            "messages": [dict(r) for r in c.execute(
                "SELECT * FROM messages WHERE id > ? ORDER BY id DESC LIMIT 50", (since,))],
        }


@app.post("/api/status", dependencies=[Depends(auth)])
def set_status(s: StatusIn):
    with db() as c:
        c.execute(
            "UPDATE status SET agent=?, state=?, doing=?, blocked_on=?, updated_at=? WHERE lane=?",
            (s.agent, s.state, s.doing, s.blocked_on, now(), s.lane),
        )
    return {"ok": True}


@app.post("/api/tasks", dependencies=[Depends(auth)])
def add_task(t: TaskIn):
    with db() as c:
        cur = c.execute(
            "INSERT INTO tasks (lane,title,status,owner,updated_at) VALUES (?,?,?,?,?)",
            (t.lane, t.title, t.status, t.owner, now()),
        )
        return {"id": cur.lastrowid}


@app.patch("/api/tasks/{task_id}", dependencies=[Depends(auth)])
def patch_task(task_id: int, p: TaskPatch):
    fields = {k: v for k, v in p.model_dump().items() if v is not None}
    if not fields:
        raise HTTPException(400, "Nothing to update")
    with db() as c:
        sets = ", ".join(f"{k}=?" for k in fields) + ", updated_at=?"
        cur = c.execute(f"UPDATE tasks SET {sets} WHERE id=?", (*fields.values(), now(), task_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "No such task")
    return {"ok": True}


@app.post("/api/messages", dependencies=[Depends(auth)])
def post_message(m: MessageIn):
    to = m.to.strip().lower()
    if to != "all" and not (to.startswith("lane-") and to[5:].isdigit() and int(to[5:]) in LANES):
        raise HTTPException(400, "to must be 'all' or 'lane-1'..'lane-4'")
    with db() as c:
        cur = c.execute(
            "INSERT INTO messages (sender,recipient,text,created_at) VALUES (?,?,?,?)",
            (m.sender, to, m.text, now()),
        )
        return {"id": cur.lastrowid}


# ---------------------------------------------------------------------------
# Plain-text board for Claude sessions
# ---------------------------------------------------------------------------


def ago(iso: Optional[str]) -> str:
    if not iso:
        return "never"
    mins = int((datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() // 60)
    return "just now" if mins < 1 else f"{mins}m ago" if mins < 120 else f"{mins // 60}h ago"


def et(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(ET).strftime("%H:%M")


@app.get("/board", response_class=PlainTextResponse, dependencies=[Depends(auth)])
def board(lane: Optional[int] = None, since: int = 0):
    """Everything a Claude session needs in one read. ?lane=N filters messages to that lane + all."""
    out = [f"SchoolImpact+ tracker  {datetime.now(ET).strftime('%H:%M')} ET  (hacking stops 15:00, freeze 14:15-14:30)", ""]
    with db() as c:
        out.append("LANES")
        for r in c.execute("SELECT * FROM status ORDER BY lane"):
            line = f"  {r['lane']} {LANES[r['lane']]:<30} {r['state']:<11} {r['doing'] or '-'}"
            if r["agent"]:
                line += f"  [{r['agent']}, {ago(r['updated_at'])}]"
            if r["blocked_on"]:
                line += f"  BLOCKED ON: {r['blocked_on']}"
            out.append(line)
        out += ["", "OPEN TASKS (id lane status title)"]
        q = "SELECT * FROM tasks WHERE status NOT IN ('done','cut')"
        args: tuple = ()
        if lane:
            q += " AND lane=?"
            args = (lane,)
        for r in c.execute(q + " ORDER BY lane, id", args):
            owner = f" ({r['owner']})" if r["owner"] else ""
            note = f" - {r['note']}" if r["note"] else ""
            out.append(f"  #{r['id']:<3} L{r['lane']} {r['status']:<8} {r['title']}{owner}{note}")
        done = c.execute("SELECT COUNT(*) FROM tasks WHERE status='done'").fetchone()[0]
        total = c.execute("SELECT COUNT(*) FROM tasks WHERE status!='cut'").fetchone()[0]
        out.append(f"  ({done}/{total} done)")
        out += ["", "MESSAGES (newest first" + (f", for lane-{lane} + all" if lane else "") + ")"]
        mq = "SELECT * FROM messages WHERE id > ?"
        margs: tuple = (since,)
        if lane:
            mq += " AND recipient IN ('all', ?)"
            margs = (since, f"lane-{lane}")
        rows = list(c.execute(mq + " ORDER BY id DESC LIMIT 20", margs))
        if not rows:
            out.append("  (none)")
        for r in rows:
            out.append(f"  #{r['id']} {et(r['created_at'])} {r['sender']} -> {r['recipient']}: {r['text']}")
        last = c.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
        out += ["", f"Next check: /board?lane={lane or 'N'}&since={last} shows only newer messages."]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Human dashboard
# ---------------------------------------------------------------------------

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>SchoolImpact+ tracker</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{font:14px/1.45 system-ui,sans-serif;margin:0;background:#f6f6f4;color:#1d1d1b}
header{padding:14px 20px;background:#1d1d1b;color:#fff;display:flex;gap:16px;align-items:center}
header h1{font-size:16px;margin:0;font-weight:600}#clock{opacity:.7}
main{display:grid;grid-template-columns:1.2fr 1fr;gap:16px;padding:16px 20px}
section{background:#fff;border:1px solid #e2e2de;border-radius:8px;padding:12px 14px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#666;margin:0 0 8px}
table{width:100%;border-collapse:collapse}td{padding:5px 6px;border-top:1px solid #eee;vertical-align:top}
.s{font-size:12px;padding:1px 7px;border-radius:10px;background:#eee;white-space:nowrap}
.working,.doing{background:#e5f4e4}.blocked{background:#fbebeb;color:#9b1c1c;font-weight:600}.done{background:#e7f1fb}
.muted{color:#888;font-size:12px}.msg{border-top:1px solid #eee;padding:6px 0}
form{display:flex;gap:6px;margin-top:8px}input,select{font:inherit;padding:5px 7px;border:1px solid #ccc;border-radius:5px}
input[name=text]{flex:1}button{font:inherit;padding:5px 12px;border:0;border-radius:5px;background:#1d1d1b;color:#fff;cursor:pointer}
#gate{padding:40px;text-align:center}@media(max-width:900px){main{grid-template-columns:1fr}}
</style></head><body>
<header><h1>SchoolImpact+ tracker</h1><span id="clock"></span><span class="muted" style="margin-left:auto;color:#bbb">auto-refresh 15s</span></header>
<div id="gate" hidden><p>Team token:</p><input id="tok" type="password" size="40"> <button onclick="saveTok()">Open</button></div>
<main id="app" hidden>
 <div><section><h2>Lanes</h2><table id="lanes"></table></section>
 <section style="margin-top:16px"><h2>Tasks</h2><table id="tasks"></table></section></div>
 <section><h2>Messages</h2>
  <form onsubmit="send(event)"><input name="sender" placeholder="from (e.g. P4-A Prakash)" size="16" required>
  <select name="to"><option>all</option>__OPTS__</select><input name="text" placeholder="message" required><button>Send</button></form>
  <div id="msgs"></div></section>
</main>
<script>
const esc=s=>(s??'').toString().replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let T=localStorage.getItem('trackerToken');
function saveTok(){T=document.getElementById('tok').value.trim();localStorage.setItem('trackerToken',T);load()}
function ago(i){if(!i)return'';const m=Math.floor((Date.now()-new Date(i))/60000);return m<1?'just now':m<120?m+'m ago':Math.floor(m/60)+'h ago'}
async function api(p,o={}){o.headers=Object.assign({'X-Token':T,'Content-Type':'application/json'},o.headers||{});const r=await fetch(p,o);if(r.status==401){gate();throw 0}return r.json()}
function gate(){document.getElementById('gate').hidden=false;document.getElementById('app').hidden=true}
async function load(){if(!T)return gate();let d;try{d=await api('/api/state')}catch(e){return}
document.getElementById('gate').hidden=true;document.getElementById('app').hidden=false;
document.getElementById('lanes').innerHTML=d.lanes.map(l=>`<tr><td><b>${l.lane}</b> ${esc(l.name)}</td><td><span class="s ${l.state.replace(' ','')}">${esc(l.state)}</span></td><td>${esc(l.doing)}${l.blocked_on?`<div class="blocked s">blocked on: ${esc(l.blocked_on)}</div>`:''}<div class="muted">${esc(l.agent)} ${ago(l.updated_at)}</div></td></tr>`).join('');
const open=d.tasks.filter(t=>t.status!=='cut');const done=open.filter(t=>t.status==='done').length;
document.getElementById('tasks').innerHTML=`<tr><td colspan=4 class="muted">${done}/${open.length} done</td></tr>`+open.map(t=>`<tr><td class="muted">#${t.id}</td><td>L${t.lane}</td><td><span class="s ${t.status}">${t.status}</span></td><td>${esc(t.title)} <span class="muted">${esc(t.owner)} ${esc(t.note)}</span></td></tr>`).join('');
document.getElementById('msgs').innerHTML=d.messages.map(m=>`<div class="msg"><b>${esc(m.sender)}</b> &rarr; ${esc(m.recipient)} <span class="muted">${ago(m.created_at)}</span><div>${esc(m.text)}</div></div>`).join('')||'<p class="muted">No messages yet.</p>'}
async function send(e){e.preventDefault();const f=new FormData(e.target);await api('/api/messages',{method:'POST',body:JSON.stringify({sender:f.get('sender'),to:f.get('to'),text:f.get('text')})});e.target.text.value='';load()}
setInterval(()=>{document.getElementById('clock').textContent=new Date().toLocaleTimeString('en-US',{timeZone:'America/New_York',hour:'2-digit',minute:'2-digit'})+' ET'},1000);
load();setInterval(load,15000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE.replace("__OPTS__", "".join(f"<option>lane-{n}</option>" for n in LANES))

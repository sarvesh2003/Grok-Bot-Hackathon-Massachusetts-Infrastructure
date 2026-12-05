"""SchoolImpact+ API application shell."""

import mimetypes
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent.routes_team import router as team_router
from app.api.routes_agent import router as agent_router
from app.api.routes_data import router as data_router
from app.api.routes_plan import router as plan_router

# Module workers (MapLibre's .mjs) are refused unless served as JavaScript; slim images may not know .mjs.
mimetypes.add_type("text/javascript", ".mjs")

app = FastAPI(title="SchoolImpact+ API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Hosted demo guard. When DEMO_PASSCODE is set, every state-changing /api call (reviews, snapshots,
# decisions, planning, Grok drafts/investigations that spend credits) needs header X-Demo-Passcode.
# /api/mcp is exempt: it has its own bearer token (MCP_TOKEN). Unset locally = no check.
_PASSCODE = os.environ.get("DEMO_PASSCODE", "")
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _in_process(request: Request) -> bool:
    """Tool calls made inside this process (httpx.ASGITransport, base_url http://internal). uvicorn sets
    scope["server"] from the listening socket, so an outside request cannot claim it. Those tool calls run only
    under an already-authorized entry point (passcode-checked agent endpoints, or /api/mcp with its bearer token)."""
    server, client = request.scope.get("server") or (None,), request.scope.get("client") or (None, None)
    return server[0] == "internal" and tuple(client) == ("127.0.0.1", 123)


@app.middleware("http")
async def demo_passcode_guard(request: Request, call_next):
    path = request.url.path
    if (
        _PASSCODE
        and not _in_process(request)
        and request.method not in _SAFE_METHODS
        and path.startswith("/api/")
        and not path.startswith("/api/mcp")
        and not secrets.compare_digest(request.headers.get("x-demo-passcode", ""), _PASSCODE)
    ):
        return JSONResponse({"detail": "Demo passcode required for actions that change data."}, status_code=401)
    return await call_next(request)


app.include_router(data_router)
app.include_router(plan_router)
app.include_router(agent_router)
app.include_router(team_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    """Hosted demo only: move the app DB aside (timestamped backup, never deleted) and re-seed open corrections.

    Reviews are final by design, so each judge visit needs a fresh queue. Exists only when DEMO_PASSCODE is set,
    and the passcode guard above protects it like every other write.
    """
    if not _PASSCODE:
        return JSONResponse({"detail": "Demo reset is only available on the hosted demo."}, status_code=404)
    import shutil
    from datetime import datetime

    from app.evidence.conflicts import sync_conflicts
    from app.governance.db import _lock, db_path

    path = db_path()
    backup = None
    with _lock:
        if path.exists():
            backup = path.with_name(f"{path.stem}.backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}{path.suffix}")
            shutil.move(str(path), backup)
    seeded = sync_conflicts()
    return {"backup": backup.name if backup else None, "open_corrections": [{"id": o.id, "building_id": o.building_id, "system": o.system, "status": o.status} for o in seeded]}


# Serve the built frontend (frontend/dist) at / when present, after the API so /api/* and /health win.
_DIST = Path(os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[3] / "frontend" / "dist"))
if (_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="web")

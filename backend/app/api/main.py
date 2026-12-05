"""SchoolImpact+ API application shell."""

import mimetypes
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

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


@app.middleware("http")
async def demo_passcode_guard(request: Request, call_next):
    path = request.url.path
    if (
        _PASSCODE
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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Serve the built frontend (frontend/dist) at / when present, after the API so /api/* and /health win.
_DIST = Path(os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[3] / "frontend" / "dist"))
if (_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="web")

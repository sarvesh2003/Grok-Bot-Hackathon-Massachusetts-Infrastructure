# SchoolImpact+ hosted build: one service, frontend at /, API at /api.
# The organizers' data is fetched from the public Grokathon repo at build time (never committed here).

FROM node:22-slim AS web
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci --no-audit --no-fund
COPY frontend frontend
COPY fixtures fixtures
RUN cd frontend && npm run build

FROM python:3.11-slim AS data
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --filter=blob:none --sparse https://github.com/Enlaye/Grokathon.git /grokathon \
 && cd /grokathon && git sparse-checkout set data/schools && rm -rf .git

FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY tools tools
COPY fixtures fixtures
COPY --from=web /src/frontend/dist frontend/dist
COPY --from=data /grokathon/data/schools /srv/data/schools
ENV GROKATHON_DATA=/srv/data/schools \
    SCHOOLIMPACT_APP_DB=/data/app.sqlite \
    AGENT_CALL_LOG=/data/agent_calls.jsonl \
    MCP_REQUEST_LOG=/data/mcp_requests.jsonl \
    PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.api.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]

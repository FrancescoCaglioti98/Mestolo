# syntax=docker/dockerfile:1
#
# Mestolo: one image, FastAPI serves the API and the compiled SPA (PIANO.md §7).
#   make build                      # this platform, tagged mestolo:latest
#   make build-multiarch            # linux/amd64 + linux/arm64 (buildx, OCI archive)
#
# Base images are pinned to exact tags; update them together with docs/DECISIONI.md.

# --- 1. frontend: Vite build --------------------------------------------------
# The SPA output is plain JS/CSS/HTML, identical for every target platform: build it once on
# the build machine's own platform instead of emulating Node for each target.
FROM --platform=$BUILDPLATFORM node:22.24.0-trixie-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- 2. backend dependencies: uv sync into a virtualenv ----------------------
FROM python:3.12.16-slim-trixie AS backend
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# --- 3. runtime ---------------------------------------------------------------
FROM python:3.12.16-slim-trixie AS runtime

# The app runs as uid/gid 1000; the entrypoint starts as root only to prepare /data.
RUN groupadd --gid 1000 mestolo \
    && useradd --uid 1000 --gid 1000 --home-dir /app --no-create-home \
       --shell /usr/sbin/nologin mestolo

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Europe/Rome \
    MESTOLO_DATA_DIR=/data \
    MESTOLO_STATIC_DIR=/app/static

WORKDIR /app
COPY --from=backend /app/.venv /app/.venv
COPY backend/app ./app
# Alembic migrations, applied at startup by the db.migrate hook (app/migrations.py).
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY --from=frontend /src/frontend/dist ./static
COPY docker/entrypoint.sh /usr/local/bin/mestolo-entrypoint
RUN chmod 0755 /usr/local/bin/mestolo-entrypoint \
    && python -c "import app.main; from app.migrations import head_revision; assert head_revision()" \
    && test -f /app/static/index.html

VOLUME ["/data"]
EXPOSE 8080

# The slim image has no curl: the healthcheck uses Python's urllib.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4).status == 200 else 1)"]

ENTRYPOINT ["mestolo-entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]

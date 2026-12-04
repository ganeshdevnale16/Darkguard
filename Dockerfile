# DarkGuard AI: one image with the web app and the API (Render single service, or any container host).
# Celery worker / scheduler use the same image with a different command.

# ---- 1. build the React frontend
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. API + browser scanner (Ubuntu 24.04: the platform Playwright's own images use)
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH DG_STATIC_DIR=/app/static
WORKDIR /app
# libatomic1: needed by Playwright's bundled Node driver. postgresql-client: bootstrap script.
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv libatomic1 postgresql-client ca-certificates \
 && python3 -m venv /opt/venv \
 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* \
 && chmod -R a+rX /ms-playwright
COPY backend/ ./
COPY --from=web /web/dist /app/static
RUN chmod +x scripts/*.sh \
 && useradd --create-home --uid 10001 darkguard && mkdir -p /app/var && chown -R darkguard /app/var
USER darkguard
EXPOSE 8000
# PORT is set by the host (Render, Railway, Fly); 8000 locally. See backend/scripts/start.sh.
CMD ["./scripts/start.sh"]

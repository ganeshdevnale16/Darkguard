# API, Celery worker and beat share this image; the command decides the role.
# Ubuntu 24.04 is the platform Playwright's own images use, so Chromium and its system
# libraries install reliably.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
# libatomic1: needed by Playwright's bundled Node driver. postgresql-client: bootstrap script.
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv libatomic1 postgresql-client ca-certificates \
 && python3 -m venv /opt/venv \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* \
 && chmod -R a+rX /ms-playwright
COPY . .
RUN chmod +x scripts/*.sh \
 && useradd --create-home --uid 10001 darkguard && mkdir -p /app/var && chown -R darkguard /app/var
USER darkguard
EXPOSE 8000
# PORT is set by most hosts (Render, Railway, Fly); 8000 locally. See scripts/start.sh.
CMD ["./scripts/start.sh"]

# API, Celery worker and beat share this image; the command decides the role.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium \
 && apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY . .
RUN useradd --create-home --uid 10001 darkguard && mkdir -p /app/var && chown -R darkguard /app/var
USER darkguard
EXPOSE 8000
# PORT is set by most hosts (Render, Railway, Fly); 8000 locally. See scripts/start.sh.
CMD ["./scripts/start.sh"]

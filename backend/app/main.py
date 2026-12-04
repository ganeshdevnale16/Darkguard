"""DarkGuard AI API."""
import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import (
    ai_providers,
    assets,
    auth,
    checklists,
    demo,
    evidence,
    findings,
    marketplaces,
    misc,
    orgs,
    quickcheck,
    remediation,
    reports,
    scans,
)
from app.core.config import get_settings
from app.evidence import storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
settings = get_settings()

app = FastAPI(title="DarkGuard AI API", version="0.1.0",
              description="Dark pattern detection, evidence and compliance workflow. Findings are potential issues "
                          "for human review, never legal determinations.",
              docs_url="/api/docs", openapi_url="/api/openapi.json")

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Correlation-ID"])


WEB_CSP = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
           "connect-src 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def headers_and_correlation(request: Request, call_next):
    cid = request.headers.get("x-correlation-id") or uuid.uuid4().hex
    request.scope["headers"] = [h for h in request.scope["headers"] if h[0] != b"x-correlation-id"] + [
        (b"x-correlation-id", cid.encode()[:64])]
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = cid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    path = request.url.path
    if path.startswith("/api/docs"):
        pass
    elif path.startswith("/api"):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    else:  # the web app (single-service deploys)
        response.headers.setdefault("Content-Security-Policy", WEB_CSP)
        if settings.env == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    return response


def _problem(status: int, detail, request: Request):
    return JSONResponse({"type": "about:blank", "title": "Error", "status": status, "detail": detail,
                         "correlation_id": request.headers.get("x-correlation-id")}, status_code=status,
                        media_type="application/problem+json")


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    return _problem(exc.status_code, exc.detail, request)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    errors = [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return _problem(422, errors, request)


@app.exception_handler(storage.Missing)
async def evidence_missing(request: Request, exc: storage.Missing):
    return _problem(410, "This evidence file is no longer stored on the server (the server was restarted without "
                         "permanent file storage). The record and its SHA-256 hash are kept. Run the scan again to "
                         "capture a new copy, and ask your admin to connect S3/R2 storage.", request)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logging.getLogger("darkguard").exception("unhandled error")
    return _problem(500, "internal error; quote the correlation id when reporting it", request)


for r in (auth.router, auth.me_router, orgs.router, assets.router, scans.router, findings.router, evidence.router,
          remediation.router, reports.router, ai_providers.router, marketplaces.router, checklists.router, misc.router,
          misc.admin, demo.router, quickcheck.router):
    app.include_router(r, prefix="/api/v1")


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------- web app (optional)
# When the built frontend is present (single Render service, Docker image), serve it from the same origin.
_static = Path(settings.static_dir) if settings.static_dir else None
if _static and (_static / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def web_app(full_path: str):
        if full_path.startswith("api/"):
            raise StarletteHTTPException(404, "not found")
        candidate = (_static / full_path).resolve()
        if full_path and candidate.is_file() and _static.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_static / "index.html", headers={"Cache-Control": "no-cache"})


@app.on_event("startup")
def _start_scheduler():
    # Single-service deploys (DG_CELERY_EAGER) have no Celery beat: run scheduled scans and marketplace syncs in-process.
    s = get_settings()
    if s.celery_eager and s.env != "test":
        from app.workers.schedules import start_in_process_scheduler

        start_in_process_scheduler()

"""DarkGuard AI API."""
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import (
    ai_providers,
    assets,
    auth,
    evidence,
    findings,
    marketplaces,
    misc,
    orgs,
    remediation,
    reports,
    scans,
)
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
settings = get_settings()

app = FastAPI(title="DarkGuard AI API", version="0.1.0",
              description="Dark pattern detection, evidence and compliance workflow. Findings are potential issues "
                          "for human review, never legal determinations.",
              docs_url="/api/docs", openapi_url="/api/openapi.json")

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Correlation-ID"])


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
    if not request.url.path.startswith("/api/docs"):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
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


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logging.getLogger("darkguard").exception("unhandled error")
    return _problem(500, "internal error; quote the correlation id when reporting it", request)


for r in (auth.router, auth.me_router, orgs.router, assets.router, scans.router, findings.router, evidence.router,
          remediation.router, reports.router, ai_providers.router, marketplaces.router, misc.router, misc.admin):
    app.include_router(r, prefix="/api/v1")


@app.get("/api/health")
def health():
    return {"status": "ok"}

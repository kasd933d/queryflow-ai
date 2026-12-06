"""FastAPI application: CORS, rate limiting, security headers, routers."""

from __future__ import annotations

import time

# Started before the heavy imports below so the log line at the end of this
# module shows what a cold serverless start actually costs.
_MODULE_STARTED = time.perf_counter()

import logging  # noqa: E402
import re  # noqa: E402

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .db import DatabaseUnavailable
from .errors import ApiError, LlmError
from .limiter import limiter
from .routes import auth, chat, health, insert, logs, schema

logging.basicConfig(
    level=logging.DEBUG if settings.is_development else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("queryflow")

MAX_BODY_BYTES = 64 * 1024

app = FastAPI(
    title="QueryFlow AI",
    version="1.0.0",
    description="Conversational MySQL assistant with SQL guards and human-approved inserts.",
)

app.state.limiter = limiter


@app.middleware("http")
async def harden_responses(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_BODY_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "VALIDATION_ERROR",
                            "message": "Request body is too large (limit 64 KB).",
                        }
                    },
                )
        except ValueError:
            pass

    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
        logger.info(
            "request %s %s -> %s in %d ms",
            request.method,
            request.url.path,
            response.status_code,
            int((time.perf_counter() - started) * 1000),
        )
    return response


# Added after `harden_responses` so CORS is the outermost layer: a request rejected
# above (for example an oversized body) still carries the headers a browser needs
# to read the error. `Accept` is CORS-safelisted and needs no entry here.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    max_age=600,
)


def _redact(message: str) -> str:
    return re.sub(r"(password|passwd|pwd)=[^@\s;&]+", r"\1=***", message, flags=re.IGNORECASE)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:  # noqa: ARG001
    body: dict = {"error": {"code": exc.code, "message": exc.message}}
    if exc.fields:
        body["fields"] = exc.fields
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:  # noqa: ARG001
    detail = exc.detail
    if isinstance(detail, dict) and "error" in detail:
        body = detail
    else:
        body = {
            "error": {
                "code": "INTERNAL_ERROR" if exc.status_code >= 500 else "VALIDATION_ERROR",
                "message": str(detail) if detail else "Request failed.",
            }
        }
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:  # noqa: ARG001
    fields: dict[str, str] = {}
    for error in exc.errors():
        location = [str(part) for part in error.get("loc", []) if part not in ("body", "query")]
        fields[".".join(location) or "request"] = error.get("msg", "Invalid value")
    return JSONResponse(
        status_code=422,
        content={
            "error": {"code": "VALIDATION_ERROR", "message": "The request was invalid."},
            "fields": fields,
        },
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:  # noqa: ARG001
    return JSONResponse(
        status_code=429,
        content={
            "error": {
                "code": "RATE_LIMITED",
                "message": "Too many requests. Please wait a moment and try again.",
            }
        },
    )


@app.exception_handler(LlmError)
async def llm_error_handler(request: Request, exc: LlmError) -> JSONResponse:  # noqa: ARG001
    logger.warning("LLM failure: %s", _redact(str(exc)))
    return JSONResponse(
        status_code=502,
        content={
            "error": {
                "code": "LLM_ERROR",
                "message": "The AI provider could not answer that. Please retry.",
            }
        },
    )


@app.exception_handler(DatabaseUnavailable)
async def db_error_handler(request: Request, exc: DatabaseUnavailable) -> JSONResponse:  # noqa: ARG001
    logger.error("Database unavailable: %s", _redact(str(exc)))
    message = "The database is unavailable. Please retry in a moment."
    if settings.is_development:
        message = f"{message} ({_redact(str(exc))[:300]})"
    return JSONResponse(
        status_code=503,
        content={"error": {"code": "DB_UNAVAILABLE", "message": message}},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:  # noqa: ARG001
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "Something went wrong. Please try again.",
            }
        },
    )


app.include_router(auth.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(insert.router, prefix="/api")
app.include_router(schema.router, prefix="/api")
app.include_router(logs.router, prefix="/api")
app.include_router(health.router, prefix="/api")


logger.info("startup: app imported in %d ms", int((time.perf_counter() - _MODULE_STARTED) * 1000))


@app.get("/")
def index() -> dict:
    return {
        "name": "QueryFlow AI",
        "status": "ok",
        "docs": "/docs",
        "api": "/api",
    }

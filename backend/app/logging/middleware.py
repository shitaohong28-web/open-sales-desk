from __future__ import annotations

from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from .config import get_logger

_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")
logger = get_logger("app.request")


def get_correlation_id() -> str:
    return _correlation_id.get()


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", "").strip()[:128] or uuid4().hex
        token = _correlation_id.set(request_id)
        started = perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            logger.info("request_completed", extra={"fields": {
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000),
            }})
            return response
        except Exception:
            # Do not serialize exception messages or trace locals: either may
            # contain request/customer content from a parser or validation path.
            logger.error("request_failed", extra={"fields": {
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "duration_ms": round((perf_counter() - started) * 1000),
            }})
            raise
        finally:
            _correlation_id.reset(token)

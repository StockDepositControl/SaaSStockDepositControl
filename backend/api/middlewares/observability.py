import json
import logging
import math
import os
import re
import sys
import time
import uuid
from typing import Optional

from backend.adapters.database.multi_tenant import reset_request_id, set_request_id
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

ACCESS_LOGGER_NAME = "backend.api.access"
REQUEST_ID_HEADER = "X-Request-ID"
DEFAULT_SLOW_REQUEST_THRESHOLD_MS = 1000.0
HEALTH_PATHS = frozenset({"/health", "/api/v1/health"})

_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")

access_logger = logging.getLogger(ACCESS_LOGGER_NAME)


class _StdoutHandler(logging.StreamHandler):
    """StreamHandler bound to the *current* sys.stdout (survives stream swaps)."""

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, _value) -> None:
        pass


def configure_access_logger() -> logging.Logger:
    """Attaches a single stdout handler at INFO level unless already configured."""
    if not access_logger.handlers:
        access_logger.addHandler(_StdoutHandler())
        access_logger.setLevel(logging.INFO)
    return access_logger


def parse_slow_request_threshold_ms(raw: Optional[str]) -> float:
    """Parses SLOW_REQUEST_THRESHOLD_MS; invalid or negative values fall back."""
    try:
        value = float(raw) if raw is not None else DEFAULT_SLOW_REQUEST_THRESHOLD_MS
    except ValueError:
        return DEFAULT_SLOW_REQUEST_THRESHOLD_MS
    if not math.isfinite(value) or value < 0:
        return DEFAULT_SLOW_REQUEST_THRESHOLD_MS
    return value


def select_log_level(
    path: str, status_code: int, duration_ms: float, slow_threshold_ms: float
) -> int:
    """WARNING (5xx or slow) > DEBUG (successful health probe) > INFO."""
    if status_code >= 500 or duration_ms >= slow_threshold_ms:
        return logging.WARNING
    if path in HEALTH_PATHS and status_code < 400:
        return logging.DEBUG
    return logging.INFO


def resolve_request_id(raw: Optional[str]) -> str:
    """Keeps a safe incoming correlation id, otherwise generates a UUIDv4."""
    if raw is not None and _REQUEST_ID_PATTERN.fullmatch(raw):
        return raw
    return str(uuid.uuid4())


class RequestObservabilityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, slow_request_threshold_ms: Optional[float] = None):
        super().__init__(app)
        if slow_request_threshold_ms is None:
            slow_request_threshold_ms = parse_slow_request_threshold_ms(
                os.getenv("SLOW_REQUEST_THRESHOLD_MS")
            )
        self.slow_request_threshold_ms = slow_request_threshold_ms

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        token = set_request_id(request_id)
        started = time.perf_counter()
        # Assume failure until a response is produced: unhandled exceptions are
        # still logged as 500 before Starlette's ServerErrorMiddleware handles them.
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            duration_ms = (time.perf_counter() - started) * 1000
            self._log(request, request_id, status_code, duration_ms)
            reset_request_id(token)

    def _log(
        self, request: Request, request_id: str, status_code: int, duration_ms: float
    ) -> None:
        path = request.url.path
        # tenant/branch come from request.state: inner middleware ContextVar
        # mutations are not visible here (BaseHTTPMiddleware copies the context).
        payload = {
            "event": "http_request",
            "request_id": request_id,
            "method": request.method,
            "path": path,
            "status_code": status_code,
            "duration_ms": round(duration_ms, 3),
            "tenant_id": getattr(request.state, "tenant_id", None),
            "branch_id": getattr(request.state, "branch_id", None),
        }
        level = select_log_level(
            path, status_code, duration_ms, self.slow_request_threshold_ms
        )
        access_logger.log(level, json.dumps(payload))

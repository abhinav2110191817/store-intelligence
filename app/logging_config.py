from __future__ import annotations

import logging
import time
import uuid

from fastapi import Request
from pythonjsonlogger import jsonlogger
from starlette.middleware.base import BaseHTTPMiddleware


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(jsonlogger.JsonFormatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


class RequestLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        trace_id = request.headers.get("x-trace-id", str(uuid.uuid4()))
        start = time.perf_counter()
        event_count = None
        response = None
        try:
            if request.url.path == "/events/ingest":
                body = await request.body()
                event_count = body.count(b"event_id")
                async def receive():
                    return {"type": "http.request", "body": body}
                request = Request(request.scope, receive)
            response = await call_next(request)
            return response
        finally:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            logging.info(
                "request",
                extra={
                    "trace_id": trace_id,
                    "store_id": request.path_params.get("id"),
                    "endpoint": request.url.path,
                    "latency_ms": latency_ms,
                    "event_count": event_count,
                    "status_code": getattr(response, "status_code", 500),
                },
            )

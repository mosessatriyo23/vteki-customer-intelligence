import logging
import os
import re
import time
from uuid import uuid4

import anyio
import jwt
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.config import JWT_ALGORITHM, JWT_SECRET
from api.database import SessionLocal
from api.diagnostics import log_safe_exception
from api.models import AuditEvent

logger = logging.getLogger(__name__)


def get_request_id(request: object) -> str:
    """Return the per-request short ID from request.state, falling back to a fresh UUID."""
    state = getattr(request, "state", None)
    request_id = getattr(state, "request_id", None)
    if isinstance(request_id, str) and request_id.strip():
        return request_id[:64]
    return uuid4().hex


def record_audit_event(
    session: Session,
    *,
    correlation_id: str,
    event_type: str,
    actor_id: int | None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    details: dict | None = None,
    request_id: str | None = None,
) -> AuditEvent:
    resolved_request_id = (request_id or uuid4().hex)[:64]
    event = AuditEvent(
        request_id=resolved_request_id,
        correlation_id=correlation_id[:128],
        actor_id=actor_id,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details or {},
        method="SYSTEM",
        path="/internal/audit",
        status_code=200,
    )
    session.add(event)
    return event


class AuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)

        request_id = uuid4().hex
        incoming_correlation_id = request.headers.get("x-correlation-id", "")
        correlation_id = (
            incoming_correlation_id
            if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", incoming_correlation_id)
            else request_id
        )
        request.state.request_id = request_id
        request.state.correlation_id = correlation_id
        status_code = 500

        async def send_with_ids(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Correlation-ID"] = correlation_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_ids)
        finally:
            # The inner ASGI app has exited, including yield-dependency cleanup.
            # Never wait synchronously for a pool slot on the event loop.
            # Container readiness probes are infrastructure traffic, not
            # business actions. Excluding them avoids filling the append-only
            # audit trail with a synthetic health-check event every interval.
            if request.url.path != "/health":
                authorization = request.headers.get("authorization", "")
                actor_id = self._actor_id(authorization)
                session_factory = getattr(
                    request.app.state, "audit_session_factory", SessionLocal
                )

                def persist() -> None:
                    max_attempts = 4
                    for attempt in range(max_attempts):
                        try:
                            with session_factory() as session:
                                session.add(
                                    AuditEvent(
                                        request_id=request_id,
                                        correlation_id=correlation_id,
                                        actor_id=actor_id,
                                        method=request.method,
                                        path=request.url.path[:512],
                                        status_code=status_code,
                                        client_ip=(
                                            request.client.host
                                            if request.client
                                            else None
                                        ),
                                        user_agent=request.headers.get(
                                            "user-agent", ""
                                        )[:512]
                                        or None,
                                    )
                                )
                                session.commit()
                            return
                        except (SQLAlchemyTimeoutError, OperationalError) as exc:
                            is_transient_lock = isinstance(
                                exc, SQLAlchemyTimeoutError
                            ) or ("locked" in str(exc).lower())
                            if not is_transient_lock or attempt == max_attempts - 1:
                                raise
                            time.sleep(0.025 * (attempt + 1))

                try:
                    # Finish this awaited write even if the request was cancelled.
                    with anyio.CancelScope(shield=True):
                        await run_in_threadpool(persist)
                except Exception as error:
                    log_safe_exception(
                        logger,
                        request=request,
                        stage="audit_persist",
                        error=error,
                    )

    @staticmethod
    def _actor_id(authorization: str) -> int | None:
        scheme, _, token = authorization.partition(" ")
        secret = os.getenv("JWT_SECRET") or JWT_SECRET
        if scheme.lower() != "bearer" or not secret:
            return None
        try:
            return int(jwt.decode(token, secret, algorithms=[JWT_ALGORITHM])["sub"])
        except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
            return None

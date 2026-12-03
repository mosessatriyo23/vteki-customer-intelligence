import logging
import os
import re
from uuid import uuid4

import jwt
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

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


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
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
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            # Container readiness probes are infrastructure traffic, not
            # business actions. Excluding them avoids filling the append-only
            # audit trail with a synthetic health-check event every interval.
            if request.url.path != "/health":
                authorization = request.headers.get("authorization", "")
                actor_id = self._actor_id(authorization)
                session_factory = getattr(
                    request.app.state, "audit_session_factory", SessionLocal
                )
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
                                    request.client.host if request.client else None
                                ),
                                user_agent=request.headers.get("user-agent", "")[:512]
                                or None,
                            )
                        )
                        session.commit()
                except Exception as error:
                    log_safe_exception(
                        logger,
                        request=request,
                        stage="audit_persist",
                        error=error,
                    )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Correlation-ID"] = correlation_id
        return response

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

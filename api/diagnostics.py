import logging
import traceback

from sqlalchemy.exc import DisconnectionError, OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SECURITY_RESPONSE_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
)


class SecurityHeadersMiddleware:
    """Attach baseline HTTP security headers to every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for key, value in SECURITY_RESPONSE_HEADERS:
                    if key not in headers:
                        headers[key] = value
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


def log_safe_exception(
    logger: logging.Logger,
    *,
    request: Request,
    stage: str,
    error: Exception,
) -> None:
    """Log exception type and traceback frames without logging exception text."""
    request_id = getattr(request.state, "request_id", "unknown")
    correlation_id = getattr(request.state, "correlation_id", "unknown")
    stack_frames = "".join(traceback.format_tb(error.__traceback__)).rstrip()
    logger.error(
        "Request failed request_id=%s correlation_id=%s stage=%s exception_type=%s\n%s",
        request_id,
        correlation_id,
        stage,
        type(error).__name__,
        stack_frames or "<traceback unavailable>",
    )


class SafeExceptionMiddleware:
    """Keep unexpected application exceptions out of HTTP responses and raw logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        response_started = False

        async def send_with_tracking(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_with_tracking)
        except Exception as error:
            if scope["type"] != "http":
                raise
            request = Request(scope, receive=receive)
            log_safe_exception(
                logging.getLogger("api.request"),
                request=request,
                stage="request_handler",
                error=error,
            )
            if response_started:
                return
            headers: dict[str, str] = {}
            request_id = getattr(request.state, "request_id", None)
            correlation_id = getattr(request.state, "correlation_id", None)
            if isinstance(request_id, str) and request_id:
                headers["X-Request-ID"] = request_id
            if isinstance(correlation_id, str) and correlation_id:
                headers["X-Correlation-ID"] = correlation_id
            if isinstance(
                error, (SQLAlchemyTimeoutError, OperationalError, DisconnectionError)
            ):
                headers["Retry-After"] = "2"
                response = JSONResponse(
                    status_code=503,
                    content={
                        "detail": "Layanan database sementara tidak tersedia. Silakan coba lagi."
                    },
                    headers=headers,
                )
            else:
                response = JSONResponse(
                    status_code=500,
                    content={"detail": "Internal server error"},
                    headers=headers,
                )
            await response(scope, receive, send)

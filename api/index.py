from starlette.types import ASGIApp, Receive, Scope, Send

from api.main import app as fastapi_app


class StripApiPrefixMiddleware:
    """Strip the /api prefix added by Vercel routing before FastAPI handles the request."""

    def __init__(self, inner_app: ASGIApp) -> None:
        self.inner_app = inner_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path", "")
            if path == "/api":
                scope = dict(scope, path="/")
            elif path.startswith("/api/"):
                scope = dict(scope, path=path[4:])
        await self.inner_app(scope, receive, send)


app = StripApiPrefixMiddleware(fastapi_app)

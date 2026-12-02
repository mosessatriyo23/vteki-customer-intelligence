import os

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import logging

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from starlette.requests import Request

from api.auth import LoginRequest, login
from api.diagnostics import SafeExceptionMiddleware
from api.models import Role, User
from api.security import hash_password


def make_request(correlation_id: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/auth/login",
            "headers": [],
            "query_string": b"",
            "server": ("test", 80),
            "client": ("test", 1),
            "scheme": "https",
            "http_version": "1.1",
            "state": {
                "request_id": "request-test",
                "correlation_id": correlation_id,
            },
        }
    )


class ExistingUserQuery:
    def __init__(self, user: User) -> None:
        self.user = user

    def options(self, *_args, **_kwargs):
        return self

    def filter(self, *_args, **_kwargs):
        return self

    def first(self) -> User:
        return self.user


class ExistingUserDatabase:
    def __init__(self, user: User) -> None:
        self.user = user

    def query(self, _model):
        return ExistingUserQuery(self.user)


def make_user() -> User:
    return User(
        id=7,
        email="admin@example.com",
        password_hash=hash_password("correct-horse-battery"),
        roles=[Role(name="admin")],
        is_active=True,
    )


def test_login_valid_credentials_produce_bearer_token_without_logging_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="api.auth")
    response = login(
        LoginRequest(email="admin@example.com", password="correct-horse-battery"),
        make_request("login-success-test"),
        ExistingUserDatabase(make_user()),
    )

    assert response.token_type == "bearer"
    assert response.access_token
    assert caplog.text == ""


def test_login_invalid_password_remains_401() -> None:
    with pytest.raises(HTTPException) as result:
        login(
            LoginRequest(email="admin@example.com", password="incorrect"),
            make_request("login-invalid-password-test"),
            ExistingUserDatabase(make_user()),
        )

    assert result.value.status_code == 401
    assert result.value.detail == "Invalid email or password"


def test_login_database_exception_logs_safe_diagnostics(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_marker = "database-password=must-not-appear"

    class FailingDatabase:
        def query(self, _model):
            raise OperationalError("SELECT users", {}, RuntimeError(secret_marker))

    caplog.set_level(logging.ERROR, logger="api.auth")
    with pytest.raises(HTTPException) as result:
        login(
            LoginRequest(email="admin@example.com", password="incorrect"),
            make_request("login-db-failure-test"),
            FailingDatabase(),
        )

    assert result.value.status_code == 503
    assert result.value.detail == "Authentication service unavailable"
    assert "request-test" in caplog.text
    assert "login-db-failure-test" in caplog.text
    assert "stage=user_lookup" in caplog.text
    assert "exception_type=OperationalError" in caplog.text
    assert "api/auth.py" in caplog.text or "api\\auth.py" in caplog.text
    assert secret_marker not in caplog.text


def test_login_jwt_exception_logs_type_and_trace_without_secret(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_marker = "JWT_SECRET=must-not-appear"

    def fail_token_creation(_user: User) -> str:
        raise RuntimeError(secret_marker)

    monkeypatch.setattr("api.auth.create_access_token", fail_token_creation)
    caplog.set_level(logging.ERROR, logger="api.auth")
    with pytest.raises(HTTPException) as result:
        login(
            LoginRequest(email="admin@example.com", password="correct-horse-battery"),
            make_request("login-jwt-failure-test"),
            ExistingUserDatabase(make_user()),
        )

    assert result.value.status_code == 503
    assert result.value.detail == "Authentication service unavailable"
    assert "stage=jwt_creation" in caplog.text
    assert "exception_type=RuntimeError" in caplog.text
    assert secret_marker not in caplog.text


def test_unhandled_exception_returns_safe_asgi_response(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_marker = "database-password=must-not-appear"

    async def failing_app(_scope, _receive, _send):
        raise RuntimeError(secret_marker)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    sent = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/auth/login",
        "headers": [],
        "query_string": b"",
        "server": ("test", 80),
        "client": ("test", 1),
        "scheme": "https",
        "http_version": "1.1",
        "state": {
            "request_id": "request-test",
            "correlation_id": "login-unhandled-test",
        },
    }
    caplog.set_level(logging.ERROR, logger="api.request")
    coroutine = SafeExceptionMiddleware(failing_app)(scope, receive, send)
    with pytest.raises(StopIteration):
        coroutine.send(None)

    response_start = next(
        message for message in sent if message["type"] == "http.response.start"
    )
    response_body = next(
        message for message in sent if message["type"] == "http.response.body"
    )["body"]
    assert response_start["status"] == 500
    assert response_body == b'{"detail":"Internal server error"}'
    assert "stage=request_handler" in caplog.text
    assert "exception_type=RuntimeError" in caplog.text
    assert "login-unhandled-test" in caplog.text
    assert secret_marker not in caplog.text
    assert secret_marker.encode() not in response_body

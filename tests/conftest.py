import sys

import pytest


@pytest.fixture(autouse=True)
def _reset_login_rate_limiter_between_tests():
    yield
    auth_module = sys.modules.get("api.auth")
    if auth_module is not None and hasattr(auth_module, "login_rate_limiter"):
        auth_module.login_rate_limiter.reset()

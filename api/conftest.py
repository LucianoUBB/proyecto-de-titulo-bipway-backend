import pytest


@pytest.fixture(autouse=True)
def _reset_limiter():
    """Limpia el estado del rate limiter entre tests."""
    yield

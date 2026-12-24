import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from app.core.middleware import rate_limiter, spend_guard
from app.main import app


@pytest.fixture(autouse=True)
def _reset_global_limiters():
    """Tránh state in-memory của rate-limiter/spend-guard rò giữa các test."""
    rate_limiter.requests.clear()
    spend_guard.spent_usd = 0.0
    yield
    rate_limiter.requests.clear()
    spend_guard.spent_usd = 0.0


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac

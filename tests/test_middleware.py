import pytest
from httpx import AsyncClient
from app.core.middleware import (
    anonymize_client_ip,
    RateLimiter,
    SpendGuard,
    spend_guard,
)


def test_ip_anonymization_no_raw_ip():
    raw_ip = "192.168.1.100"
    anon1 = anonymize_client_ip(raw_ip)
    anon2 = anonymize_client_ip(raw_ip)

    # Tính nhất quán trong cùng 1 ngày
    assert anon1 == anon2
    # Tuyệt đối không chứa IP thô
    assert raw_ip not in anon1
    assert len(anon1) == 16


def test_rate_limiter_limit_enforced():
    limiter = RateLimiter(limit_per_minute=3)
    client_id = "test-client"

    assert limiter.is_allowed(client_id)[0] is True
    assert limiter.is_allowed(client_id)[0] is True
    assert limiter.is_allowed(client_id)[0] is True

    # Lượt thứ 4 phải bị từ chối
    allowed, retry_after = limiter.is_allowed(client_id)
    assert allowed is False
    assert retry_after > 0


def test_spend_guard():
    guard = SpendGuard(max_usd_per_day=5.0)
    assert guard.is_exceeded() is False

    guard.record_spend(3.0)
    assert guard.is_exceeded() is False

    guard.record_spend(2.5)
    assert guard.is_exceeded() is True


@pytest.mark.asyncio
async def test_spend_guard_middleware_blocks(client: AsyncClient):
    # Kích hoạt spend guard vượt ngưỡng
    spend_guard.record_spend(100.0)
    try:
        response = await client.get("/")
        assert response.status_code == 503
        data = response.json()
        assert data["code"] == "SPEND_GUARD_EXCEEDED"
    finally:
        # Reset lại để không ảnh hưởng test khác
        spend_guard.spent_usd = 0.0

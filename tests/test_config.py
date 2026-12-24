import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_allowed_origins_parsing():
    # JSON format
    s1 = Settings(ALLOWED_ORIGINS='["http://example.com", "http://localhost:3000"]')
    assert s1.ALLOWED_ORIGINS == ["http://example.com", "http://localhost:3000"]

    # Comma-separated format
    s2 = Settings(ALLOWED_ORIGINS="http://foo.com, https://bar.com")
    assert s2.ALLOWED_ORIGINS == ["http://foo.com", "https://bar.com"]

    # Wildcard string
    s3 = Settings(ALLOWED_ORIGINS="*")
    assert s3.ALLOWED_ORIGINS == ["*"]


def test_default_config_values():
    s = Settings()
    assert s.LLM_PROVIDER in ["mock", "gemini", "anthropic"]
    assert s.RATE_LIMIT_PER_MIN > 0
    assert s.SPEND_GUARD_USD_PER_DAY > 0
    assert s.DATABASE_URL.startswith("postgresql://")
    # Mặc định an toàn: không có token dùng được, không mở CORS wildcard
    assert s.ADMIN_TOKEN == ""
    assert "*" not in s.ALLOWED_ORIGINS


def test_production_requires_admin_token():
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", ADMIN_TOKEN="")
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", ADMIN_TOKEN="change-this-token-in-production")


def test_production_rejects_wildcard_origin():
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            ADMIN_TOKEN="a-real-secret-token-for-test",
            ALLOWED_ORIGINS="*",
        )
    # Cấu hình production hợp lệ phải khởi tạo được
    ok = Settings(
        ENVIRONMENT="production",
        ADMIN_TOKEN="a-real-secret-token-for-test",
        ALLOWED_ORIGINS="https://partner.example.com",
    )
    assert ok.ALLOWED_ORIGINS == ["https://partner.example.com"]

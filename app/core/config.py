from typing import Literal
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import json

# Origin mặc định cho môi trường phát triển cục bộ. Production phải cấu hình
# ALLOWED_ORIGINS cụ thể qua biến môi trường, không dùng mặc định này.
DEV_ALLOWED_ORIGINS = ["http://localhost:5173", "http://localhost:7860"]

_PLACEHOLDER_ADMIN_TOKENS = {
    "change-this-token-in-production",
    "dev-admin-token-change-in-production",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/ro_luat"

    # LLM & Embedding Providers
    LLM_PROVIDER: Literal["gemini", "anthropic", "mock"] = "mock"
    LLM_API_KEY: str | None = None
    EMBED_PROVIDER: Literal["gemini", "anthropic", "mock"] = "mock"
    # Kích thước vector embedding; phải khớp với Embedder đang dùng (mock mặc định 384).
    # Đổi giá trị này đồng nghĩa phải tạo lại cột vector ở cấp DB (migration mới) và reindex.
    EMBED_DIM: int = 384

    # Admin Token: không có giá trị mặc định dùng được; production bắt buộc cấu hình (xem _validate_production).
    ADMIN_TOKEN: str = ""

    # Security & Rate Limiting
    ALLOWED_ORIGINS: list[str] = Field(default_factory=lambda: list(DEV_ALLOWED_ORIGINS))
    RATE_LIMIT_PER_MIN: int = 60
    SPEND_GUARD_USD_PER_DAY: float = 10.0

    # System & Release
    RELEASE_ID: str = "v0.1.0-dev"
    ENVIRONMENT: str = "development"
    PORT: int = 7860
    HOST: str = "0.0.0.0"

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: object) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip() for v in value]
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return list(DEV_ALLOWED_ORIGINS)
            if value.startswith("[") and value.endswith("]"):
                try:
                    parsed = json.loads(value)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed]
                except Exception:
                    pass
            return [item.strip() for item in value.split(",") if item.strip()]
        return list(DEV_ALLOWED_ORIGINS)

    @model_validator(mode="after")
    def _validate_production(self) -> "Settings":
        """Chặn cấu hình production không an toàn ngay khi khởi động.

        Áp dụng cho ENVIRONMENT=production: bắt buộc ADMIN_TOKEN bí mật thật
        và ALLOWED_ORIGINS liệt kê origin cụ thể (không wildcard).
        """
        if self.ENVIRONMENT == "production":
            if not self.ADMIN_TOKEN or self.ADMIN_TOKEN in _PLACEHOLDER_ADMIN_TOKENS:
                raise ValueError(
                    "ADMIN_TOKEN bắt buộc đặt giá trị bí mật khi ENVIRONMENT=production"
                )
            if "*" in self.ALLOWED_ORIGINS:
                raise ValueError(
                    "ALLOWED_ORIGINS không được là '*' khi ENVIRONMENT=production; "
                    "hãy liệt kê từng origin cụ thể"
                )
        return self


settings = Settings()

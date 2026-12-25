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
    # Kích thước vector embedding; phải khớp với Embedder đang dùng (mock mặc định 768 —
    # cùng chiều cắt MRL khuyến nghị của gemini-embedding-001, xem docs/adr/0001).
    # Đổi giá trị này đồng nghĩa phải tạo lại cột vector ở cấp DB (migration mới) và reindex.
    EMBED_DIM: int = 768
    EMBED_API_KEY: str | None = None  # trống thì Embedder dùng LLM_API_KEY

    # Provider thật (Gemini/Anthropic) — tên model/base URL cấu hình được, đổi qua env.
    # Mặc định là hồ sơ free/nhỏ đã chốt (ADR 0001): Flash-Lite + Embedding cắt 768.
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBED_MODEL: str = "gemini-embedding-001"  # xuất 768 chiều qua outputDimensionality
    GEMINI_API_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    ANTHROPIC_MODEL: str = "claude-haiku-4-5"
    ANTHROPIC_API_BASE_URL: str = "https://api.anthropic.com"
    LLM_TIMEOUT_SECONDS: float = 60.0
    LLM_TEMPERATURE: float = 0.0  # đặc tả M4: nhiệt độ thấp

    # Admin Token: không có giá trị mặc định dùng được; production bắt buộc cấu hình (xem _validate_production).
    ADMIN_TOKEN: str = ""

    # Security & Rate Limiting
    ALLOWED_ORIGINS: list[str] = Field(default_factory=lambda: list(DEV_ALLOWED_ORIGINS))
    RATE_LIMIT_PER_MIN: int = 60
    SPEND_GUARD_USD_PER_DAY: float = 10.0

    # Ingest (M3)
    CHUNK_MAX_CHARS: int = 2000  # Điều dài hơn ngưỡng này bị tách theo Khoản
    INGEST_LOW_TEXT_PAGE_CHARS: int = 50  # Trang ít ký tự hơn ngưỡng bị nghi là ảnh/scan

    # Ask / retrieval (M4)
    QUESTION_MAX_CHARS: int = 1000
    ASK_TOP_K: int = 8
    ASK_CANDIDATE_LIMIT: int = 50  # mỗi danh sách ứng viên (từ khoá/vector) lấy tối đa chừng này từ DB
    REQUIRE_VERIFIED_CHUNKS: bool = False  # False: vẫn dùng chunk chưa duyệt nhưng gắn cờ unverified
    ASK_MIN_RELEVANCE_SCORE: float = 0.01  # ngưỡng điểm liên quan cho verifier (RRF scale)
    ASK_ROUTER_LLM_ENABLED: bool = False  # phân loại bằng LLM cho câu mơ hồ (tắt mặc định)
    ALLOW_JSONL_FALLBACK: bool = True  # dev/demo: đọc data/processed/*.jsonl khi DB chưa sẵn sàng

    # Freshness (M5)
    STALE_AFTER_DAYS: int = 3
    FRESHNESS_STORE: str = "auto"  # auto | db | file
    SYSTEM_STATE_FILE: str = "data/system_state.json"

    # Partners & stats (M6)
    PARTNER_STORE: str = "auto"  # auto | db | file
    PARTNERS_FILE: str = "data/partners.json"
    EVENTS_FILE: str = "data/events.jsonl"
    STATS_MIN_CELL_COUNT: int = 20  # k-anonymity: ô thống kê nhỏ hơn k bị ẩn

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

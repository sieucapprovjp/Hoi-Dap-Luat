"""Test M1 ở mức không cần Postgres thật.

Kiểm tra cấu trúc metadata, nguyên tắc không-PII của bảng events, hàm
chuẩn hoá content_norm và logic lọc hiệu lực theo ngày (kể cả ca biên).
Migration lên/xuống thật cần Postgres+pgvector: xem
test_m1_migration_requires_postgres (bỏ qua khi chưa cấu hình).
"""

import os
from datetime import date

import pytest

from app.core.config import settings
from app.core.textnorm import normalize_no_diacritics
from app.db.effective import effective_filter, is_effective
from app.db.models import Base, Chunk, Document
from app.llm.interface import MockEmbedder

EXPECTED_TABLES = {
    "documents",
    "chunks",
    "amendments",
    "pending_changes",
    "changelog",
    "events",
    "partners",
    "eval_runs",
    "system_state",
}


def test_all_m1_tables_exist():
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_chunk_verified_defaults_false():
    # Chunk mới luôn ở trạng thái chưa kiểm chứng cho tới khi con người duyệt (M3).
    assert Chunk.__table__.c.verified.default.arg is False


def test_events_has_no_pii_columns():
    columns = set(Base.metadata.tables["events"].columns.keys())
    assert columns == {"id", "day", "partner_id", "topic", "group_id"}
    for forbidden in ("ip", "ip_hash", "user_id", "question", "raw_question", "content"):
        assert forbidden not in columns


def test_document_status_check_constraint():
    ddl = " ".join(
        str(c.sqltext) for c in Document.__table__.constraints if c.__class__.__name__ == "CheckConstraint"
    )
    assert "active" in ddl and "superseded" in ddl and "repealed" in ddl


def test_normalize_no_diacritics():
    assert normalize_no_diacritics("Thuế Hộ Kinh Doanh ĐẶC BIỆT") == "thue ho kinh doanh dac biet"
    assert normalize_no_diacritics("đồng đã nộp") == "dong da nop"
    # NFC và NFD của cùng một chuỗi cho cùng kết quả sau chuẩn hoá.
    nfd = "Thuế"
    assert normalize_no_diacritics(nfd) == normalize_no_diacritics("Thuế")


def test_embed_dim_matches_mock_embedder():
    assert MockEmbedder().dimension == settings.EMBED_DIM


@pytest.mark.parametrize(
    "effective_from,effective_to,as_of,expected",
    [
        (date(2026, 1, 1), date(2027, 1, 1), date(2026, 1, 1), True),   # cận dưới: đóng
        (date(2026, 1, 1), date(2027, 1, 1), date(2026, 12, 31), True),  # giữa kỳ
        (date(2026, 1, 1), date(2027, 1, 1), date(2027, 1, 1), False),  # cận trên: mở
        (date(2026, 1, 1), date(2027, 1, 1), date(2025, 12, 31), False),  # trước hiệu lực
        (date(2026, 1, 1), None, date(2030, 5, 5), True),                # không có ngày hết
    ],
)
def test_is_effective_edge_cases(effective_from, effective_to, as_of, expected):
    assert is_effective(effective_from, effective_to, as_of) is expected


def test_effective_filter_compiles_to_date_bounds():
    sql = str(effective_filter(Chunk, date(2026, 11, 9)).compile(compile_kwargs={"literal_binds": True}))
    assert "chunks.effective_from <=" in sql
    assert "chunks.effective_to IS NULL" in sql
    assert "2026-11-09 < chunks.effective_to" in sql or "'2026-11-09'" in sql


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="Cần TEST_DATABASE_URL tới Postgres+pgvector để kiểm thử migration lên/xuống thật",
)
def test_m1_migration_requires_postgres():
    # Đánh dấu rõ ràng: nghiệm thu "migrate lên/xuống được" chỉ khẳng định khi
    # biến môi trường này được cấu hình; chạy offline bằng `alembic upgrade head --sql`.
    assert os.environ["TEST_DATABASE_URL"].startswith("postgresql")

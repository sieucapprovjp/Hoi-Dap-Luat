"""Tích hợp DB thật (Postgres+pgvector): ingest CLI -> DB -> truy xuất SQL -> /v1/ask.

Chỉ chạy khi cấu hình TEST_DATABASE_URL (xem test_m1_schema.py). Dùng văn bản
mẫu trong tests/fixtures, số hiệu IT-TEST-01, và tự dọn dữ liệu sau test.
Mọi chunk tạo ra đều verified=false cho tới bước `verify` trong test.
"""

import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.db.session import normalize_database_url

REPO_ROOT = Path(__file__).resolve().parent.parent
SO_HIEU = "IT-TEST-01"
QUOTE = "Văn bản này quy định về kê khai thuế đối với hộ kinh doanh theo quy định hiện hành."


def _run(cmd: list[str], env: dict) -> subprocess.CompletedProcess:
    result = subprocess.run(
        [sys.executable, *cmd], cwd=REPO_ROOT, env=env,
        capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, f"{' '.join(cmd)} thất bại:\n{result.stdout}\n{result.stderr}"
    return result


def _delete_test_document(url: str) -> None:
    engine = create_engine(normalize_database_url(url))
    try:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM documents WHERE so_hieu = :s"), {"s": SO_HIEU})
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="Cần TEST_DATABASE_URL tới Postgres+pgvector để kiểm thử đường DB thật",
)
@pytest.mark.asyncio
async def test_ingest_db_roundtrip_and_ask(monkeypatch):
    from app.llm.interface import MockEmbedder, MockLLMClient
    from app.retrieval.service import ask_question
    from app.retrieval.sources import records_from_db, records_from_db_candidates

    url = os.environ["TEST_DATABASE_URL"]
    env = {**os.environ, "DATABASE_URL": url, "TEST_DATABASE_URL": url}
    _run(["-m", "alembic", "upgrade", "head"], env)
    _delete_test_document(url)
    try:
        ingest_cmd = [
            "-m", "app.ingest", "run",
            "--pdf", "tests/fixtures/sample-van-ban.txt",
            "--so-hieu", SO_HIEU,
            "--title", "Văn bản mẫu tích hợp DB",
            "--issued", "2026-01-01",
            "--effective", "2026-01-01",
            "--source-url", "https://example.test/it-01",
        ]
        first = _run(ingest_cmd, env)
        assert f"Đã nạp" in first.stdout

        # Chạy lại cùng file: idempotent theo file_sha256, không tạo bản sao.
        second = _run(ingest_cmd, env)
        assert "đã được nạp trước đó" in second.stdout

        monkeypatch.setattr(settings, "DATABASE_URL", url)
        as_of = date(2026, 6, 1)
        records = [r for r in records_from_db(as_of) if r.so_hieu == SO_HIEU]
        assert records, "chunk từ ingest phải đọc lại được từ DB"
        assert all(not r.verified for r in records)
        target = next(r for r in records if QUOTE in r.content)

        # Truy xuất ứng viên bằng SQL GIN full-text trên content_norm.
        candidates = records_from_db_candidates(
            as_of, "Hộ kinh doanh kê khai thuế theo quy định nào?"
        )
        assert any(r.id == target.id for r in candidates)

        # Duyệt văn bản bằng CLI verify rồi mới hỏi đáp (verified trong citation).
        _run(["-m", "app.ingest", "verify", "--so-hieu", SO_HIEU], env)
        verified_records = [
            r for r in records_from_db(as_of) if r.so_hieu == SO_HIEU
        ]
        assert all(r.verified for r in verified_records)

        llm = MockLLMClient(
            default_response={
                "answer": "Theo quy định hiện hành, văn bản quy định về kê khai thuế "
                          "đối với hộ kinh doanh.",
                "citations": [{"chunk_id": target.id, "quote": QUOTE}],
                "insufficient": False,
            }
        )
        outcome = await ask_question(
            question="Hộ kinh doanh kê khai thuế theo quy định nào?",
            llm=llm,
            embedder=MockEmbedder(),
            as_of=as_of,
            records_loader=lambda q, e: records_from_db_candidates(as_of, q, e),
        )
        assert outcome["status"] == "answered"
        assert outcome["citations"][0]["so_hieu"] == SO_HIEU
        assert outcome["citations"][0]["verified"] is True
    finally:
        _delete_test_document(url)

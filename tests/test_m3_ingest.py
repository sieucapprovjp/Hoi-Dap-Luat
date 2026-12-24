"""Test M3: tách cấu trúc, làm sạch, dry-run JSONL, amend đóng hiệu lực.

Không cần DB: parser/cleaner là hàm thuần; đường ghi DB dùng cùng các hàm
này (app/ingest/cli.py) và chỉ được kiểm chứng đầy đủ khi có Postgres.
"""

import json
from datetime import date
from types import SimpleNamespace

from pypdf import PdfWriter

from app.core.textnorm import normalize_no_diacritics
from app.db.effective import is_effective
from app.ingest.amend import AmendmentSpec, apply_amendment, load_amendments
from app.ingest.cli import main as ingest_main
from app.ingest.extract import PageText, extract_pages, quality_report
from app.ingest.normalize_text import clean_pages
from app.ingest.split import parse_structure

from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "sample-van-ban.txt"


def _fixture_text() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_parse_counts_articles_clauses_points():
    result = parse_structure(clean_pages([PageText(1, _fixture_text())]), max_chars=10_000)
    assert result.chapters == 1
    assert result.articles == 2
    assert result.clauses == 2
    assert result.points == 3  # a), b), đ)
    # Dưới ngưỡng độ dài: mỗi Điều là một chunk.
    assert [c.level for c in result.chunks] == ["article", "article"]


def test_parse_path_text():
    result = parse_structure(clean_pages([PageText(1, _fixture_text())]), max_chars=10_000)
    assert result.chunks[0].path_text == "Chương II > Điều 1"
    assert result.chunks[0].article == "1"
    assert "được ghi nhận riêng" in result.chunks[0].content


def test_parse_long_article_splits_by_clause():
    result = parse_structure(clean_pages([PageText(1, _fixture_text())]), max_chars=120)
    clause_chunks = [c for c in result.chunks if c.level == "clause"]
    assert len(clause_chunks) == 2
    assert clause_chunks[0].path_text == "Chương II > Điều 1 > Khoản 1"
    assert clause_chunks[0].clause == "1"
    assert clause_chunks[1].path_text == "Chương II > Điều 1 > Khoản 2"
    # Điểm nằm trong nội dung Khoản 2.
    assert "a) Trường hợp thứ nhất" in clause_chunks[1].content


def test_clean_removes_repeated_header_footer_and_joins_lines():
    pages = [
        PageText(1, "CỔNG THÔNG TIN\nĐiều 1. Nội dung được trình bày\ntrên hai dòng nối nhau.\nTrang 1"),
        PageText(2, "CỔNG THÔNG TIN\nĐiều 2. Nội dung trang hai.\nTrang 2"),
        PageText(3, "CỔNG THÔNG TIN\nĐiều 3. Nội dung trang ba.\nTrang 3"),
    ]
    cleaned = clean_pages(pages)
    assert "CỔNG THÔNG TIN" not in cleaned
    assert "\nTrang " not in cleaned
    assert "trên hai dòng nối nhau." in cleaned
    assert "Điều 1. Nội dung được trình bày trên hai dòng nối nhau." in cleaned


def test_quality_report_flags_blank_pdf_page(tmp_path):
    pdf = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with pdf.open("wb") as fh:
        writer.write(fh)
    pages = extract_pages(pdf)
    report = quality_report(pages)
    assert report["total_pages"] == 1
    assert report["low_text_pages"] == [1]


def test_dry_run_writes_jsonl_without_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "processed").mkdir(parents=True)
    source = tmp_path / "sample.txt"
    source.write_text(_fixture_text(), encoding="utf-8")
    rc = ingest_main(
        [
            "run", "--pdf", str(source), "--so-hieu", "TEST-001",
            "--title", "Văn bản mẫu", "--effective", "2026-01-01",
            "--issued", "2025-12-01", "--dry-run",
        ]
    )
    assert rc == 0
    out = tmp_path / "data" / "processed" / "TEST-001.jsonl"
    records = [json.loads(ln) for ln in out.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 2
    assert records[0]["verified"] is False
    assert records[0]["content_norm"] == normalize_no_diacritics(records[0]["content"])
    assert records[0]["path_text"] == "Chương II > Điều 1"
    # Chạy lại cùng lệnh không nhân bản dòng (ghi đè cùng file dry-run).
    ingest_main(
        ["run", "--pdf", str(source), "--so-hieu", "TEST-001",
         "--title", "Văn bản mẫu", "--effective", "2026-01-01", "--dry-run"]
    )
    again = out.read_text(encoding="utf-8").splitlines()
    assert len(again) == 2


def test_amend_load_and_close_effective():
    text = (
        "- amending: '99/2026'\n  amended: '01/2026'\n  article: '1'\n  clause: '1'\n"
        "  action: replace\n  effective_from: '2026-07-01'\n"
    )
    import tempfile
    from pathlib import Path

    path = Path(tempfile.mktemp(suffix=".yaml"))
    path.write_text(text, encoding="utf-8")
    specs = load_amendments(path)
    assert specs[0].action == "replace"
    assert specs[0].effective_from == date(2026, 7, 1)

    old_chunk = SimpleNamespace(
        doc_id=7, article="1", clause="1",
        effective_from=date(2026, 1, 1), effective_to=None,
    )
    other = SimpleNamespace(
        doc_id=7, article="2", clause="1",
        effective_from=date(2026, 1, 1), effective_to=None,
    )
    closed = apply_amendment([old_chunk, other], specs[0], amended_doc_id=7)
    assert closed == 1
    assert old_chunk.effective_to == date(2026, 7, 1)
    assert other.effective_to is None
    # Trước ngày sửa đổi: chunk cũ còn hiệu lực; từ ngày sửa đổi: không còn.
    assert is_effective(old_chunk.effective_from, old_chunk.effective_to, date(2026, 6, 30))
    assert not is_effective(old_chunk.effective_from, old_chunk.effective_to, date(2026, 7, 1))


def test_amend_insert_closes_nothing():
    spec = AmendmentSpec(
        amending="99/2026", amended="01/2026", article="1", clause=None,
        action="insert", effective_from=date(2026, 7, 1),
    )
    chunk = SimpleNamespace(
        doc_id=1, article="1", clause="1",
        effective_from=date(2026, 1, 1), effective_to=None,
    )
    assert apply_amendment([chunk], spec, amended_doc_id=1) == 0
    assert chunk.effective_to is None

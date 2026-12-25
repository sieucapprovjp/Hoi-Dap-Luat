"""CLI ingest M3.

    python -m app.ingest run --pdf data/raw/<file>.pdf --so-hieu X --title "..."
        --issued 2026-04-29 --effective 2026-01-01 --source-url <url> [--dry-run] [--ocr]
    python -m app.ingest reindex --all
    python -m app.ingest amend --file data/amendments.yaml
    python -m app.ingest review --so-hieu X
    python -m app.ingest verify (--chunk-id N | --so-hieu X)

Không tải gì từ internet; chỉ đọc file cục bộ. `--dry-run` ghi
data/processed/<so_hieu>.jsonl và không chạm DB.
"""

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.textnorm import normalize_no_diacritics
from app.ingest.amend import apply_amendment, load_amendments
from app.ingest.extract import extract_pages, quality_report, try_ocr_low_text_pages
from app.ingest.normalize_text import clean_pages
from app.ingest.split import parse_structure
from app.llm.interface import Embedder, get_embedder

PROCESSED_DIR = Path("data/processed")


def _processed_path(so_hieu: str) -> Path:
    """Đường file dry-run theo số hiệu; thay `/` để số hiệu thật (68/2026/NĐ-CP)
    không tạo thư mục con trong data/processed."""
    safe = so_hieu.replace("/", "-").replace("\\", "-")
    return PROCESSED_DIR / f"{safe}.jsonl"


async def _embed_with_retry(embedder: Embedder, texts: list[str], attempts: int = 3) -> list[list[float]]:
    last_exc: Exception | None = None
    for _ in range(attempts):
        try:
            return await embedder.embed(texts)
        except Exception as exc:  # thử lại theo đặc tả M3 mục 5
            last_exc = exc
    assert last_exc is not None
    raise last_exc


def _parse_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"{field} phải ở định dạng YYYY-MM-DD, nhận được: {value}") from exc


def cmd_run(args: argparse.Namespace) -> int:
    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        print(f"Không tìm thấy file: {pdf_path}", file=sys.stderr)
        return 1
    pages = extract_pages(pdf_path)
    report = quality_report(pages)
    print(f"Báo cáo chất lượng: {json.dumps(report, ensure_ascii=False)}")
    if report["low_text_pages"]:
        print(
            f"CẢNH BÁO: trang {report['low_text_pages']} có quá ít ký tự, nghi là ảnh/scan.",
            file=sys.stderr,
        )
        if args.ocr and pdf_path.suffix.lower() == ".pdf":
            try:
                pages = try_ocr_low_text_pages(pages, pdf_path)
                report = quality_report(pages)
                print(f"Báo cáo chất lượng sau OCR: {json.dumps(report, ensure_ascii=False)}")
            except RuntimeError as exc:
                print(f"OCR không chạy được: {exc}", file=sys.stderr)

    parsed = parse_structure(clean_pages(pages), max_chars=settings.CHUNK_MAX_CHARS)
    print(
        f"Cấu trúc: {parsed.chapters} chương, {parsed.articles} điều, "
        f"{parsed.clauses} khoản, {parsed.points} điểm -> {len(parsed.chunks)} chunk"
    )
    effective_from = _parse_date(args.effective, "--effective")

    if args.dry_run:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        out_path = _processed_path(args.so_hieu)
        with out_path.open("w", encoding="utf-8") as fh:
            for draft in parsed.chunks:
                fh.write(
                    json.dumps(
                        {
                            "so_hieu": args.so_hieu,
                            "title": args.title,
                            "path_text": draft.path_text,
                            "article": draft.article,
                            "clause": draft.clause,
                            "point": draft.point,
                            "content": draft.content,
                            "content_norm": normalize_no_diacritics(draft.content),
                            "effective_from": effective_from.isoformat(),
                            "verified": False,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        print(f"[dry-run] Đã ghi {len(parsed.chunks)} chunk vào {out_path} (không ghi DB)")
        return 0

    # Đường ghi DB: idempotent theo file_sha256, chunk mới verified=false.
    from app.db.models import Chunk, Document
    from app.db.session import session_scope

    file_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    embedder = get_embedder()
    vectors = asyncio.run(
        _embed_with_retry(embedder, [c.content for c in parsed.chunks])
    ) if parsed.chunks else []
    with session_scope() as session:
        existing = session.scalar(select(Document).where(Document.file_sha256 == file_sha))
        if existing is not None:
            print(f"File đã được nạp trước đó (so_hieu={existing.so_hieu}); bỏ qua để tránh trùng.")
            return 0
        document = Document(
            so_hieu=args.so_hieu,
            title=args.title,
            doc_type="van_ban",
            issued_on=_parse_date(args.issued, "--issued") if args.issued else None,
            effective_from=effective_from,
            source_url=args.source_url,
            file_sha256=file_sha,
        )
        session.add(document)
        session.flush()
        for draft, vector in zip(parsed.chunks, vectors, strict=True):
            session.add(
                Chunk(
                    doc_id=document.id,
                    path_text=draft.path_text,
                    article=draft.article,
                    clause=draft.clause,
                    point=draft.point,
                    content=draft.content,
                    content_norm=normalize_no_diacritics(draft.content),
                    embedding=vector,
                    embed_model=embedder.model_name,
                    effective_from=effective_from,
                    verified=False,
                    release_id=settings.RELEASE_ID,
                )
            )
    print(f"Đã nạp {len(parsed.chunks)} chunk cho văn bản {args.so_hieu} (verified=false, chờ duyệt).")
    return 0


def cmd_reindex(args: argparse.Namespace) -> int:
    from app.db.reindex import reindex

    from app.db.session import session_scope

    with session_scope() as session:
        count = asyncio.run(reindex(session, stale_only=args.stale_only))
    print(f"Đã reindex {count} chunk.")
    return 0


def cmd_amend(args: argparse.Namespace) -> int:
    from app.db.models import Amendment, Chunk, Document
    from app.db.session import session_scope

    specs = load_amendments(Path(args.file))
    with session_scope() as session:
        for spec in specs:
            amending = session.scalar(select(Document).where(Document.so_hieu == spec.amending))
            amended = session.scalar(select(Document).where(Document.so_hieu == spec.amended))
            if amending is None or amended is None:
                print(
                    f"Bỏ qua sửa đổi {spec.amended}: không tìm thấy văn bản amending hoặc amended.",
                    file=sys.stderr,
                )
                continue
            session.add(
                Amendment(
                    amending_doc_id=amending.id,
                    amended_doc_id=amended.id,
                    amended_article=spec.article,
                    amended_clause=spec.clause,
                    action=spec.action,
                    effective_from=spec.effective_from,
                    note=spec.note,
                )
            )
            chunks = list(
                session.scalars(select(Chunk).where(Chunk.doc_id == amended.id))
            )
            closed = apply_amendment(chunks, spec, amended.id)
            print(
                f"{spec.action} Điều {spec.article} Khoản {spec.clause} của {spec.amended}: "
                f"đóng hiệu lực {closed} chunk từ {spec.effective_from}"
            )
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    # Ưu tiên DB; khi DB chưa cấu hình thì đọc bản dry-run để đối chiếu.
    try:
        from app.db.models import Chunk, Document
        from app.db.session import session_scope

        with session_scope() as session:
            document = session.scalar(
                select(Document).where(Document.so_hieu == args.so_hieu)
            )
            if document is None:
                raise LookupError(f"Không có văn bản {args.so_hieu} trong DB")
            chunks = list(
                session.scalars(
                    select(Chunk).where(Chunk.doc_id == document.id).order_by(Chunk.id)
                )
            )
            for chunk in chunks:
                print(f"--- chunk {chunk.id} | {chunk.path_text} | verified={chunk.verified}")
                print(chunk.content)
            return 0
    except Exception as db_exc:
        jsonl_path = _processed_path(args.so_hieu)
        if jsonl_path.is_file():
            db_reason = next(
                (ln.strip() for ln in str(db_exc).splitlines() if ln.strip()),
                type(db_exc).__name__,
            )
            print(
                f"(DB không dùng được [{type(db_exc).__name__}: {db_reason[:160]}]; "
                f"đọc bản dry-run {jsonl_path})",
                file=sys.stderr,
            )
            for line in jsonl_path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                print(f"--- {record.get('path_text')} | verified={record.get('verified')}")
                print(record.get("content", ""))
            return 0
        raise SystemExit(f"Không duyệt được {args.so_hieu}: {db_exc}; cũng không có {jsonl_path}") from db_exc


def cmd_verify(args: argparse.Namespace) -> int:
    if bool(args.chunk_id) == bool(args.so_hieu):
        print("Chọn đúng một trong --chunk-id hoặc --so-hieu.", file=sys.stderr)
        return 2
    from app.db.models import Chunk, Document
    from app.db.session import session_scope

    with session_scope() as session:
        if args.chunk_id:
            chunks = [c for c in session.scalars(select(Chunk).where(Chunk.id == args.chunk_id))]
        else:
            document = session.scalar(select(Document).where(Document.so_hieu == args.so_hieu))
            if document is None:
                print(f"Không có văn bản {args.so_hieu} trong DB.", file=sys.stderr)
                return 1
            chunks = list(session.scalars(select(Chunk).where(Chunk.doc_id == document.id)))
        for chunk in chunks:
            chunk.verified = True
        print(f"Đã đặt verified=true cho {len(chunks)} chunk.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.ingest")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Nạp một file PDF văn bản vào documents/chunks")
    run_p.add_argument("--pdf", required=True)
    run_p.add_argument("--so-hieu", required=True)
    run_p.add_argument("--title", required=True)
    run_p.add_argument("--issued", default=None)
    run_p.add_argument("--effective", required=True)
    run_p.add_argument("--source-url", default=None)
    run_p.add_argument("--dry-run", action="store_true")
    run_p.add_argument("--ocr", action="store_true")
    run_p.set_defaults(func=cmd_run)

    reindex_p = sub.add_parser("reindex", help="Tính lại embedding")
    group = reindex_p.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true")
    group.add_argument("--stale-only", action="store_true")
    reindex_p.set_defaults(func=cmd_reindex)

    amend_p = sub.add_parser("amend", help="Áp dụng amendments.yaml")
    amend_p.add_argument("--file", required=True)
    amend_p.set_defaults(func=cmd_amend)

    review_p = sub.add_parser("review", help="In chunk cạnh nội dung gốc để duyệt")
    review_p.add_argument("--so-hieu", required=True)
    review_p.set_defaults(func=cmd_review)

    verify_p = sub.add_parser("verify", help="Đặt verified=true")
    verify_p.add_argument("--chunk-id", type=int, default=None)
    verify_p.add_argument("--so-hieu", default=None)
    verify_p.set_defaults(func=cmd_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

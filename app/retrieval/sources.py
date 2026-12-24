"""Nguồn chunk cho /v1/ask: DB là chính, JSONL dry-run của M3 là dự phòng dev/demo.

Khi DB truy vấn được nhưng chưa có chunk nào (chưa nạp ở môi trường dev),
hệ thống đọc data/processed/*.jsonl để demo tầng 2 chạy được ngay. Ở
production nên tắt ALLOW_JSONL_FALLBACK và chỉ dùng DB.
"""

import json
import sys
from datetime import date
from pathlib import Path

from app.core.config import settings
from app.core.textnorm import normalize_no_diacritics
from app.db.effective import effective_filter
from app.retrieval.hybrid import ChunkRecord

PROCESSED_DIR = Path("data/processed")


def records_from_db(as_of: date) -> list[ChunkRecord]:
    from sqlalchemy import select

    from app.db.models import Chunk
    from app.db.session import session_scope

    with session_scope() as session:
        chunks = list(
            session.scalars(select(Chunk).where(effective_filter(Chunk, as_of)))
        )
        records: list[ChunkRecord] = []
        for chunk in chunks:
            document = chunk.document
            records.append(
                ChunkRecord(
                    id=chunk.id,
                    so_hieu=document.so_hieu if document else "",
                    article=chunk.article,
                    clause=chunk.clause,
                    content=chunk.content,
                    content_norm=chunk.content_norm,
                    embedding=tuple(chunk.embedding) if chunk.embedding is not None else None,
                    effective_from=chunk.effective_from,
                    effective_to=chunk.effective_to,
                    verified=chunk.verified,
                    source_url=document.source_url if document else None,
                )
            )
        return records


def records_from_jsonl(processed_dir: Path = PROCESSED_DIR) -> list[ChunkRecord]:
    records: list[ChunkRecord] = []
    next_id = 1
    for path in sorted(processed_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            content = str(data.get("content") or "")
            records.append(
                ChunkRecord(
                    id=next_id,
                    so_hieu=str(data.get("so_hieu") or path.stem),
                    article=data.get("article"),
                    clause=data.get("clause"),
                    content=content,
                    content_norm=str(data.get("content_norm") or normalize_no_diacritics(content)),
                    embedding=None,  # bản dry-run chưa có embedding; tìm kiếm từ khoá vẫn chạy
                    effective_from=date.fromisoformat(str(data.get("effective_from") or "2026-01-01")),
                    effective_to=None,
                    verified=bool(data.get("verified")),
                    source_url=None,
                )
            )
            next_id += 1
    return records


def load_records(as_of: date) -> list[ChunkRecord]:
    db_error: Exception | None = None
    try:
        records = records_from_db(as_of)
        if records:
            return records
    except Exception as exc:  # DB chưa cấu hình/chưa migrate ở môi trường dev
        db_error = exc
    if not settings.ALLOW_JSONL_FALLBACK:
        if db_error is not None:
            raise db_error
        return []
    records = records_from_jsonl()
    if records:
        print(
            f"Cảnh báo: dùng {len(records)} chunk dự phòng từ JSONL ({db_error})",
            file=sys.stderr,
        )
    return records

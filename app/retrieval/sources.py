"""Nguồn chunk cho /v1/ask: DB là chính, JSONL dry-run của M3 là dự phòng dev/demo.

Khi có câu hỏi + embedding, tầng nạp ứng viên chạy SQL thật trên Postgres:
từ khoá bằng GIN full-text trên `content_norm` (cùng biểu thức index
`to_tsvector('simple', content_norm)` của migration 0001) và vector bằng
pgvector HNSW (`<=>`), rồi để `retrieve()` trộn RRF trên tập ứng viên nhỏ
(thay cho việc nạp toàn bộ chunk hiệu lực vào bộ nhớ). Khi DB chưa sẵn sàng
hoặc SQL ứng viên không cho kết quả, hệ thống quay về đường cũ: toàn bộ
chunk hiệu lực từ DB, cuối cùng là JSONL dự phòng ở môi trường dev.
"""

import json
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import text

from app.core.config import settings
from app.core.textnorm import normalize_no_diacritics
from app.db.effective import effective_filter
from app.retrieval.hybrid import ChunkRecord, query_tokens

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


_CANDIDATE_SELECT = """
SELECT c.id, c.doc_id, c.article, c.clause, c.content, c.content_norm,
       c.embedding, c.effective_from, c.effective_to, c.verified,
       d.so_hieu AS so_hieu, d.source_url AS source_url
FROM chunks c
JOIN documents d ON d.id = c.doc_id
WHERE c.effective_from <= :as_of
  AND (c.effective_to IS NULL OR :as_of < c.effective_to)
"""


def _row_to_record(row) -> ChunkRecord:
    embedding = row["embedding"]
    return ChunkRecord(
        id=int(row["id"]),
        so_hieu=str(row["so_hieu"] or ""),
        article=row["article"],
        clause=row["clause"],
        content=str(row["content"]),
        content_norm=str(row["content_norm"]),
        embedding=tuple(embedding) if embedding is not None else None,
        effective_from=row["effective_from"],
        effective_to=row["effective_to"],
        verified=bool(row["verified"]),
        source_url=row["source_url"],
    )


def records_from_db_candidates(
    as_of: date,
    question: str,
    query_embedding: list[float] | tuple[float, ...] | None = None,
    *,
    require_verified: bool = False,
    candidate_limit: int | None = None,
) -> list[ChunkRecord]:
    """Lấy ứng viên bằng SQL: GIN full-text (OR các token đã chuẩn hoá) + pgvector.

    Trả về hợp của hai danh sách ứng viên; `retrieve()` sẽ xếp hạng lại
    bằng đúng logic RRF thuần Python hiện có.
    """
    from app.db.session import session_scope

    limit = candidate_limit or settings.ASK_CANDIDATE_LIMIT
    params: dict = {"as_of": as_of, "limit": limit}
    filters = ""
    if require_verified:
        filters += " AND c.verified = TRUE"

    by_id: dict[int, ChunkRecord] = {}
    with session_scope() as session:
        tokens = query_tokens(question)
        if tokens:
            # Token chỉ gồm [a-z0-9] nên ghép tsquery an toàn; OR để khớp
            # ngữ nghĩa "xuất hiện ít nhất một từ" của keyword_ranking.
            params["qts"] = " | ".join(tokens)
            rows = session.execute(
                text(
                    _CANDIDATE_SELECT
                    + filters
                    + " AND to_tsvector('simple', c.content_norm) @@ to_tsquery('simple', :qts)"
                    + " ORDER BY ts_rank(to_tsvector('simple', c.content_norm),"
                    + " to_tsquery('simple', :qts)) DESC, c.id LIMIT :limit"
                ),
                params,
            ).mappings()
            for row in rows:
                record = _row_to_record(row)
                by_id[record.id] = record

        # Chỉ truy vấn vector khi số chiều khớp cột DB (EMBED_DIM); lệch chiều
        # thì bỏ qua danh sách vector thay vì để Postgres ném lỗi.
        if query_embedding and len(query_embedding) == settings.EMBED_DIM:
            params["vec"] = "[" + ",".join(repr(float(x)) for x in query_embedding) + "]"
            rows = session.execute(
                text(
                    _CANDIDATE_SELECT
                    + filters
                    + " AND c.embedding IS NOT NULL"
                    + " ORDER BY c.embedding <=> CAST(:vec AS vector) LIMIT :limit"
                ),
                params,
            ).mappings()
            for row in rows:
                record = _row_to_record(row)
                by_id.setdefault(record.id, record)

    return list(by_id.values())


def load_records(
    as_of: date,
    *,
    question: str | None = None,
    query_embedding: list[float] | tuple[float, ...] | None = None,
    require_verified: bool = False,
) -> list[ChunkRecord]:
    db_error: Exception | None = None
    if question is not None:
        try:
            candidates = records_from_db_candidates(
                as_of,
                question,
                query_embedding,
                require_verified=require_verified,
            )
            if candidates:
                return candidates
        except Exception as exc:  # DB chưa cấu hình/chưa migrate ở môi trường dev
            db_error = exc
    try:
        records = records_from_db(as_of)
        if records:
            return records
    except Exception as exc:  # DB chưa cấu hình/chưa migrate ở môi trường dev
        db_error = db_error or exc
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

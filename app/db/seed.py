"""Seed tối thiểu cho test/dev: một partner mẫu + vài chunk giả.

Chạy:  python -m app.db.seed   (cần DATABASE_URL tới Postgres đã migrate)

Idempotent: chạy lại không tạo bản trùng (partner theo api_key_hash của
khoá seed, document theo file_sha256 của nội dung seed). Nội dung ở đây là
văn bản giả cho test — không phải dữ kiện pháp lý thật.
"""

import hashlib
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.textnorm import normalize_no_diacritics
from app.db.models import Chunk, Document, Partner
from app.db.session import session_scope

_SEED_API_KEY = "seed-partner-key-do-not-use-in-production"
_SEED_PARTNER_NAME = "Đối tác mẫu (seed test)"
_SEED_FILE_CONTENT = "ro-luat-seed-document-v1"
_SEED_CHUNKS = [
    (
        "Điều 1",
        "1",
        None,
        "Đây là nội dung giả để kiểm thử seed của M1. Chưa phải văn bản pháp luật.",
    ),
    (
        "Điều 2",
        "2",
        "1",
        "Đây là khoản giả thứ hai để kiểm thử lọc hiệu lực theo ngày của M1.",
    ),
]


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def seed(session: Session) -> dict[str, int]:
    result = {"partners_inserted": 0, "documents_inserted": 0, "chunks_inserted": 0}

    partner_hash = _hash_key(_SEED_API_KEY)
    if session.scalar(select(Partner).where(Partner.api_key_hash == partner_hash)) is None:
        session.add(
            Partner(
                name=_SEED_PARTNER_NAME,
                api_key_hash=partner_hash,
                allowed_origins=["http://localhost:5173"],
                color="#0055aa",
                logo_url=None,
                rate_limit_per_min=60,
                active=True,
            )
        )
        result["partners_inserted"] += 1

    file_sha = hashlib.sha256(_SEED_FILE_CONTENT.encode()).hexdigest()
    document = session.scalar(select(Document).where(Document.file_sha256 == file_sha))
    if document is None:
        document = Document(
            so_hieu="SEED-001",
            title="Văn bản giả cho seed M1 (không phải pháp luật thật)",
            doc_type="seed",
            issued_on=date(2025, 12, 1),
            effective_from=date(2026, 1, 1),
            effective_to=None,
            status="active",
            source_url=None,
            file_sha256=file_sha,
        )
        session.add(document)
        session.flush()
        result["documents_inserted"] += 1
        for path_text, article, clause, content in _SEED_CHUNKS:
            session.add(
                Chunk(
                    doc_id=document.id,
                    path_text=path_text,
                    article=article,
                    clause=clause,
                    content=content,
                    content_norm=normalize_no_diacritics(content),
                    effective_from=date(2026, 1, 1),
                    verified=False,
                )
            )
            result["chunks_inserted"] += 1
    return result


def main() -> None:
    with session_scope() as session:
        print(seed(session))


if __name__ == "__main__":
    main()

"""Lệnh reindex embedding cho chunks đã có trong DB (M1 yêu cầu 3).

Mỗi chunk ghi `embed_model` khi tạo embedding. Khi đổi mô hình embedding,
các vector cũ không tương thích nên phải tính lại:

    python -m app.db.reindex --all              # tính lại toàn bộ chunk có nội dung
    python -m app.db.reindex --stale-only       # chỉ chunk lệch embed_model / chưa có vector

Embedding thật do Embedder cấu hình trong .env đảm nhiệm (mock khi test);
pipeline nạp PDF ở M3 sẽ gọi cùng cơ chế này theo lô.
"""

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk
from app.db.session import session_scope
from app.llm.interface import get_embedder

_BATCH = 32


async def reindex(session: Session, *, stale_only: bool = False) -> int:
    embedder = get_embedder()
    stmt = select(Chunk).where(Chunk.content != "")
    chunks = list(session.scalars(stmt))
    targets = [
        c
        for c in chunks
        if not stale_only or c.embed_model != embedder.model_name or c.embedding is None
    ]
    for start in range(0, len(targets), _BATCH):
        batch = targets[start : start + _BATCH]
        vectors = await embedder.embed([c.content for c in batch])
        for chunk, vector in zip(batch, vectors, strict=True):
            chunk.embedding = vector
            chunk.embed_model = embedder.model_name
    session.flush()
    return len(targets)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tính lại embedding cho chunks trong DB.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="Tính lại toàn bộ chunk")
    group.add_argument(
        "--stale-only", action="store_true", help="Chỉ tính lại chunk lệch/chưa có embedding"
    )
    args = parser.parse_args()
    with session_scope() as session:
        count = asyncio.run(reindex(session, stale_only=args.stale_only))
    print(f"Đã reindex {count} chunk.")


if __name__ == "__main__":
    main()

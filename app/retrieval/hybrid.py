"""Truy xuất lai cho M4: từ khoá (content_norm) + vector cosine, trộn bằng RRF.

Phần lõi thuần Python trên danh sách ChunkRecord để kiểm chứng được bằng
test không cần Postgres. Khi nối DB thật ở quy mô lớn, hai danh sách xếp
hạng được lấy bằng GIN full-text và pgvector HNSW trong SQL rồi trộn RRF
bằng đúng hàm `reciprocal_rank_fusion` ở đây.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from app.core.textnorm import normalize_no_diacritics
from app.db.effective import is_effective

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class ChunkRecord:
    id: int
    so_hieu: str
    article: str | None
    clause: str | None
    content: str
    content_norm: str
    embedding: tuple[float, ...] | None
    effective_from: date
    effective_to: date | None
    verified: bool = False
    source_url: str | None = None


@dataclass(frozen=True)
class ScoredChunk:
    record: ChunkRecord
    score: float


def tokenize_norm(text_norm: str) -> list[str]:
    return _TOKEN_RE.findall(text_norm)


def query_tokens(question: str) -> list[str]:
    return tokenize_norm(normalize_no_diacritics(question))


def keyword_ranking(records: list[ChunkRecord], tokens: list[str]) -> list[ChunkRecord]:
    if not tokens:
        return []
    term_counts = Counter(tokens)
    scored: list[tuple[float, int, ChunkRecord]] = []
    for record in records:
        counts = Counter(tokenize_norm(record.content_norm))
        score = sum(math.log1p(counts.get(term, 0)) for term in term_counts)
        if score > 0:
            scored.append((score, record.id, record))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [r for _, _, r in scored]


def cosine_similarity(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def vector_ranking(
    records: list[ChunkRecord], query_embedding: list[float] | tuple[float, ...] | None
) -> list[ChunkRecord]:
    if not query_embedding:
        return []
    scored: list[tuple[float, int, ChunkRecord]] = []
    for record in records:
        if record.embedding is None:
            continue
        scored.append((cosine_similarity(query_embedding, record.embedding), record.id, record))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [r for _, _, r in scored]


def reciprocal_rank_fusion(
    rankings: list[list[ChunkRecord]], *, k: int = 60
) -> list[ScoredChunk]:
    scores: dict[int, float] = {}
    by_id: dict[int, ChunkRecord] = {}
    for ranking in rankings:
        for rank, record in enumerate(ranking, start=1):
            scores[record.id] = scores.get(record.id, 0.0) + 1.0 / (k + rank)
            by_id[record.id] = record
    fused = [ScoredChunk(record=by_id[cid], score=score) for cid, score in scores.items()]
    fused.sort(key=lambda s: (-s.score, s.record.id))
    return fused


def retrieve(
    records: list[ChunkRecord],
    question: str,
    query_embedding: list[float] | tuple[float, ...] | None,
    *,
    as_of: date,
    top_k: int = 8,
    require_verified: bool = False,
) -> list[ScoredChunk]:
    eligible = [
        r
        for r in records
        if is_effective(r.effective_from, r.effective_to, as_of)
        and (r.verified or not require_verified)
    ]
    rankings = [
        keyword_ranking(eligible, query_tokens(question)),
        vector_ranking(eligible, query_embedding),
    ]
    return reciprocal_rank_fusion(rankings)[:top_k]

"""Verifier bằng mã cho câu trả lời tầng 2 (M4 mục 4) — không dùng LLM.

Kiểm tra: (a) chunk_id trích dẫn nằm trong tập đã truy xuất;
(b) quote là chuỗi con của nội dung chunk; (c) mọi con số trong answer
xuất hiện trong ít nhất một chunk được trích; (d) điểm liên quan cao nhất
đạt ngưỡng; (e) answer khác rỗng và có ít nhất một trích dẫn.
"""

import re
from dataclasses import dataclass, field

_NUMBER_RE = re.compile(r"\d[\d.,/%-]*\d|\d")


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def _normalize_number_token(token: str) -> str:
    cleaned = token.strip().strip("%")
    return re.sub(r"[.,/%-]", "", cleaned)


def extract_numbers(text: str) -> set[str]:
    return {_normalize_number_token(m) for m in _NUMBER_RE.findall(text) if m.strip()}


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)


def verify_answer(
    llm_output: dict,
    retrieved: dict[int, str],  # chunk_id -> content
    *,
    max_score: float,
    min_score: float,
) -> VerificationResult:
    errors: list[str] = []
    if llm_output.get("insufficient"):
        return VerificationResult(False, ["insufficient_evidence"])

    answer = str(llm_output.get("answer") or "")
    citations = llm_output.get("citations") or []
    if not answer.strip():
        errors.append("empty_answer")
    if not citations:
        errors.append("missing_citations")
    if max_score < min_score:
        errors.append(f"low_relevance:{max_score:.4f}<{min_score:.4f}")

    cited_numbers: set[str] = set()
    for citation in citations:
        if not isinstance(citation, dict):
            errors.append("malformed_citation")
            continue
        chunk_id = citation.get("chunk_id")
        quote = str(citation.get("quote") or "")
        if chunk_id not in retrieved:
            errors.append(f"unknown_chunk_id:{chunk_id}")
            continue
        content_norm = normalize_ws(retrieved[chunk_id])
        if not quote.strip() or normalize_ws(quote) not in content_norm:
            errors.append(f"quote_not_in_chunk:{chunk_id}")
            continue
        cited_numbers |= extract_numbers(retrieved[chunk_id])

    answer_numbers = extract_numbers(answer)
    foreign = answer_numbers - cited_numbers
    if foreign:
        errors.append(f"foreign_numbers:{','.join(sorted(foreign))}")

    return VerificationResult(ok=not errors, errors=errors)

"""POST /v1/ask — hỏi đáp tầng 2 có trích dẫn hoặc từ chối (M4)."""

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import get_optional_partner
from app.core.config import settings
from app.freshness.status import get_data_status
from app.llm.interface import get_embedder, get_llm_client
from app.partners.store import PartnerRecord
from app.retrieval.service import ask_question
from app.retrieval.sources import load_records
from app.rules.engine import DISCLAIMER
from app.stats.events import EventRecord, record_event

router = APIRouter(prefix="/v1", tags=["Ask"])


class AskRequest(BaseModel):
    question: str = Field(
        description="Câu hỏi của tiểu thương",
        examples=["Hộ kinh doanh doanh thu bao nhiêu thì được miễn thuế?"],
    )
    as_of: date | None = Field(default=None, description="Ngày áp dụng văn bản hiệu lực; mặc định hôm nay")


class CitationOut(BaseModel):
    chunk_id: int
    so_hieu: str
    article: str | None = None
    clause: str | None = None
    quote: str
    source_url: str | None = None
    effective_from: str
    verified: bool = False


class AskResponse(BaseModel):
    status: str  # answered | refused
    answer: str
    citations: list[CitationOut]
    data_status: str
    updated_at: str
    reason: str | None = None
    suggestion: str | None = None
    disclaimer: str = DISCLAIMER


@router.post("/ask", response_model=AskResponse)
async def ask_endpoint(
    payload: AskRequest,
    partner: PartnerRecord | None = Depends(get_optional_partner),
) -> AskResponse:
    if len(payload.question) > settings.QUESTION_MAX_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"Câu hỏi dài tối đa {settings.QUESTION_MAX_CHARS} ký tự",
        )
    ask_as_of = payload.as_of or date.today()
    outcome = await ask_question(
        question=payload.question,
        llm=get_llm_client(),
        embedder=get_embedder(),
        as_of=payload.as_of,
        records_loader=lambda q, e: load_records(
            ask_as_of, question=q, query_embedding=e
        ),
    )
    record_event(
        EventRecord(
            day=date.today(),
            topic=outcome.get("topic") or "unknown",
            partner_id=partner.id if partner else None,
            group_id=None,
        )
    )
    return AskResponse(
        status=outcome["status"],
        answer=outcome["answer"],
        citations=[CitationOut(**c) for c in outcome["citations"]],
        data_status=get_data_status(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        reason=outcome.get("reason"),
        suggestion=outcome.get("suggestion"),
    )

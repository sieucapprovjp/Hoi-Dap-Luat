"""POST /v1/ask — hỏi đáp tầng 2 có trích dẫn hoặc từ chối (M4)."""

from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.config import settings
from app.freshness.status import get_data_status
from app.llm.interface import get_embedder, get_llm_client
from app.retrieval.service import ask_question
from app.retrieval.sources import load_records
from app.rules.engine import DISCLAIMER

router = APIRouter(prefix="/v1", tags=["Ask"])


class AskRequest(BaseModel):
    question: str = Field(description="Câu hỏi của tiểu thương")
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


def _record_event(topic: str | None) -> None:
    """Ghi sự kiện ẩn danh (chỉ ngày + topic). Best-effort: không lưu câu hỏi/IP."""
    try:
        from app.db.models import Event
        from app.db.session import session_scope

        with session_scope() as session:
            session.add(Event(day=date.today(), partner_id=None, topic=topic or "unknown", group_id=None))
    except Exception:
        return


@router.post("/ask", response_model=AskResponse)
async def ask_endpoint(payload: AskRequest) -> AskResponse:
    if len(payload.question) > settings.QUESTION_MAX_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"Câu hỏi dài tối đa {settings.QUESTION_MAX_CHARS} ký tự",
        )
    outcome = await ask_question(
        question=payload.question,
        records=load_records(payload.as_of or date.today()),
        llm=get_llm_client(),
        embedder=get_embedder(),
        as_of=payload.as_of,
    )
    _record_event(outcome.get("topic"))
    return AskResponse(
        status=outcome["status"],
        answer=outcome["answer"],
        citations=[CitationOut(**c) for c in outcome["citations"]],
        data_status=get_data_status(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        reason=outcome.get("reason"),
        suggestion=outcome.get("suggestion"),
    )

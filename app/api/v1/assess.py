"""POST /v1/assess — xác định nghĩa vụ thuế hộ kinh doanh bằng bộ quy tắc (M2)."""

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import get_optional_partner
from app.core.config import settings
from app.freshness.status import get_data_status
from app.partners.store import PartnerRecord
from app.rules.engine import (
    DISCLAIMER,
    OutOfScopeTaxYearError,
    assess,
    estimate_annual_revenue_million_vnd,
)
from app.stats.events import EventRecord, record_event

router = APIRouter(prefix="/v1", tags=["Assess"])


class AssessRequest(BaseModel):
    revenue_million_vnd: int = Field(
        ge=0, description="Doanh thu cả năm, triệu đồng", examples=[800]
    )
    tax_year: int = Field(description="Kỳ thuế, ví dụ 2026", examples=[2026])
    industry: str | None = None
    locations: int | None = None
    channels: list[str] | None = None


class GroupOut(BaseModel):
    id: str
    label: str


class ItemOut(BaseModel):
    id: str
    kind: str
    title: str
    detail: str
    deadline: str | None = None
    legal_basis: str = ""
    verified: bool = False
    effective_from: str


class ChangeOut(BaseModel):
    id: str
    summary_vi: str
    effective_from: str
    verified: bool = False
    doc_ref: str | None = None


class AssessResponse(BaseModel):
    data_status: str
    updated_at: str
    tax_year: int
    revenue_million_vnd: int
    group: GroupOut
    must_do: list[ItemOut]
    exempt: list[ItemOut]
    notes: list[ItemOut]
    changes_affecting_you: list[ChangeOut]
    unverified: list[str]
    # TODO: điền tỷ lệ thuế theo ngành sau khi đối chiếu văn bản gốc (M2 yêu cầu 9).
    # Cố ý để null thay vì suy đoán số liệu pháp lý.
    rate_by_industry: None = None
    disclaimer: str = DISCLAIMER


def _item_out(item) -> ItemOut:
    return ItemOut(
        id=item.id,
        kind=item.kind,
        title=item.title,
        detail=item.detail,
        deadline=item.deadline,
        legal_basis=item.legal_basis,
        verified=item.verified,
        effective_from=item.effective_from.isoformat(),
    )


@router.post("/assess", response_model=AssessResponse)
async def assess_endpoint(
    payload: AssessRequest,
    partner: PartnerRecord | None = Depends(get_optional_partner),
) -> AssessResponse:
    try:
        outcome = assess(
            revenue_million_vnd=payload.revenue_million_vnd,
            tax_year=payload.tax_year,
        )
    except OutOfScopeTaxYearError as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc
    record_event(
        EventRecord(
            day=date.today(),
            topic="assess",
            partner_id=partner.id if partner else None,
            group_id=outcome.group.id,
        )
    )
    return AssessResponse(
        data_status=get_data_status(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        tax_year=payload.tax_year,
        revenue_million_vnd=payload.revenue_million_vnd,
        group=GroupOut(id=outcome.group.id, label=outcome.group.label),
        must_do=[_item_out(i) for i in outcome.must_do],
        exempt=[_item_out(i) for i in outcome.exempt],
        notes=[_item_out(i) for i in outcome.notes],
        changes_affecting_you=[
            ChangeOut(
                id=c.id,
                summary_vi=c.summary_vi,
                effective_from=c.effective_from.isoformat(),
                verified=c.verified,
                doc_ref=c.doc_ref,
            )
            for c in outcome.changes_affecting_you
        ],
        unverified=outcome.unverified,
        rate_by_industry=None,
    )


@router.get("/assess/estimate")
async def estimate_endpoint(
    avg_daily_revenue_million_vnd: float = Query(ge=0),
    days_open_per_year: int = Query(ge=1, le=366),
) -> dict:
    """Ước tính doanh thu năm từ doanh thu trung bình ngày (cho giao diện M7 dùng)."""
    try:
        estimated = estimate_annual_revenue_million_vnd(
            avg_daily_revenue_million_vnd, days_open_per_year
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc
    return {
        "avg_daily_revenue_million_vnd": avg_daily_revenue_million_vnd,
        "days_open_per_year": days_open_per_year,
        "estimated_annual_revenue_million_vnd": estimated,
        "release": settings.RELEASE_ID,
    }


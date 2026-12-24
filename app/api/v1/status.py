"""Endpoint công khai chỉ đọc: trạng thái dữ liệu và nhật ký thay đổi (M5)."""

from fastapi import APIRouter, Depends

from app.api.deps import get_optional_partner
from app.freshness.status import get_status_payload
from app.partners.store import PartnerRecord
from app.rules.engine import load_changelog

router = APIRouter(prefix="/v1", tags=["Status"])


@router.get("/status")
async def status_endpoint(
    partner: PartnerRecord | None = Depends(get_optional_partner),
) -> dict:
    return get_status_payload()


@router.get("/changelog")
async def changelog_endpoint(
    partner: PartnerRecord | None = Depends(get_optional_partner),
) -> dict:
    entries = [e.model_dump(mode="json") for e in load_changelog()]
    return {"entries": entries}

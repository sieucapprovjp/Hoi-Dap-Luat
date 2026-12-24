"""Endpoint công khai chỉ đọc: trạng thái dữ liệu và nhật ký thay đổi (M5)."""

from fastapi import APIRouter

from app.freshness.status import get_status_payload
from app.rules.engine import load_changelog

router = APIRouter(prefix="/v1", tags=["Status"])


@router.get("/status")
async def status_endpoint() -> dict:
    return get_status_payload()


@router.get("/changelog")
async def changelog_endpoint() -> dict:
    entries = [e.model_dump(mode="json") for e in load_changelog()]
    return {"entries": entries}

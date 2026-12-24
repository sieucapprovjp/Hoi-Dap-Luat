"""Thống kê ẩn danh cho quản trị (M6 mục 4): GET /admin/stats."""

from datetime import date

from fastapi import APIRouter, Header, HTTPException, Query

from app.core.config import settings
from app.stats.events import aggregate_events, list_events_for_stats

router = APIRouter(tags=["Admin"])


def _require_admin(x_admin_token: str | None) -> None:
    if not settings.ADMIN_TOKEN or x_admin_token != settings.ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Thiếu hoặc sai ADMIN_TOKEN")


@router.get("/admin/stats")
async def admin_stats(
    partner: int | None = Query(default=None),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    x_admin_token: str | None = Header(default=None),
) -> dict:
    _require_admin(x_admin_token)
    events = list_events_for_stats(partner_id=partner, date_from=date_from, date_to=date_to)
    summary = aggregate_events(events, min_cell=settings.STATS_MIN_CELL_COUNT)
    return {
        "partner_id": partner,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
        **summary,
    }

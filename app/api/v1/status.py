"""Endpoint công khai chỉ đọc: trạng thái, changelog, độ tin cậy (M5+M8)."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends

from app.api.deps import get_optional_partner
from app.freshness.status import get_status_payload
from app.partners.store import PartnerRecord
from app.rules.engine import load_changelog

REPORT_PATH = Path("eval/report.json")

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


def _latest_reliability() -> dict:
    """Bản tóm tắt eval gần nhất từ bảng eval_runs, dự phòng bằng file báo cáo."""
    try:
        from sqlalchemy import select

        from app.db.models import EvalRun
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.scalar(
                select(EvalRun).order_by(EvalRun.id.desc()).limit(1)
            )
            if row is not None and row.summary_json:
                return {
                    "status": "ok",
                    "metrics": (row.summary_json or {}).get("metrics"),
                    "run_at": row.run_at.isoformat() if row.run_at else None,
                    "release_id": row.release_id,
                }
    except Exception:
        pass
    if REPORT_PATH.is_file():
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        return {
            "status": "ok",
            "metrics": report.get("metrics"),
            "run_at": report.get("run_at"),
            "release_id": report.get("release_id"),
        }
    return {"status": "chưa đo", "metrics": None, "run_at": None, "release_id": None}


@router.get("/reliability")
async def reliability_endpoint(
    partner: PartnerRecord | None = Depends(get_optional_partner),
) -> dict:
    return _latest_reliability()

"""Khung nhúng /embed?partner=<id> (M6 mục 2).

Chỉ áp dụng `color` và `logo_url` của đối tác qua CSS variables. Mọi tham
số truy vấn khác bị bỏ qua, không phản chiếu vào nội dung. CSP
frame-ancestors lấy từ allowed_origins của đối tác.
"""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import HTMLResponse

from app.partners.store import get_partner_store

router = APIRouter(tags=["Embed"])

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent.parent / "frontend" / "dist"
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{3}$|^#[0-9a-fA-F]{6}$|^#[0-9a-fA-F]{8}$")


def _sanitize_color(value: str | None) -> str:
    return value if value and _COLOR_RE.match(value.strip()) else ""


def _sanitize_url(value: str | None) -> str:
    if value and (value.startswith("https://") or value.startswith("http://")):
        return value.replace('"', "%22").replace(")", "%29")
    return ""


def _sanitize_origin(value: str) -> str | None:
    return value if value.startswith(("http://", "https://")) else None


@router.get("/embed", response_class=HTMLResponse)
async def embed(partner: int | None = Query(default=None)) -> Response:
    color = ""
    logo = ""
    origins: list[str] = []
    if partner is not None:
        record = get_partner_store().get_by_id(partner)
        if record is None or not record.active:
            raise HTTPException(status_code=404, detail="Đối tác không tồn tại hoặc đã ngừng kích hoạt")
        color = _sanitize_color(record.color)
        logo = _sanitize_url(record.logo_url)
        origins = [o for o in (_sanitize_origin(v) for v in record.allowed_origins) if o]

    csp_parts = ["frame-ancestors 'self'", *origins]
    style = f"<style>:root{{--partner-color:{color};--partner-logo:url(&quot;{logo}&quot;);}}</style>"

    index_path = FRONTEND_DIST / "index.html"
    if index_path.is_file():
        html = index_path.read_text(encoding="utf-8").replace("</head>", f"{style}</head>", 1)
    else:
        html = (
            "<!doctype html><html lang=\"vi\"><head><meta charset=\"utf-8\">"
            f"<title>Rõ Luật</title>{style}</head>"
            "<body><div id=\"app\">Rõ Luật</div></body></html>"
        )
    return HTMLResponse(
        content=html,
        headers={"Content-Security-Policy": " ".join(csp_parts)},
    )

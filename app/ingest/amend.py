"""Áp dụng sửa đổi/bãi bỏ từ amendments.yaml do con người viết (M3 mục 6).

Không xoá chunk cũ: thay thế/bãi bỏ chỉ đóng `effective_to` của chunk bị
ảnh hưởng. Truy vấn hiệu lực theo ngày (app.db.effective) sau đó sẽ trả
chunk cũ trước ngày hiệu lực và không trả nữa từ ngày hiệu lực.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

VALID_ACTIONS = ("replace", "repeal", "insert")


@dataclass(frozen=True)
class AmendmentSpec:
    amending: str
    amended: str
    article: str | None
    clause: str | None
    action: str
    effective_from: date
    note: str | None = None


def load_amendments(path: Path) -> list[AmendmentSpec]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise ValueError("File amendments phải là danh sách các mục sửa đổi")
    specs: list[AmendmentSpec] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError(f"Mục sửa đổi không hợp lệ: {entry!r}")
        action = str(entry.get("action", ""))
        if action not in VALID_ACTIONS:
            raise ValueError(f"action phải thuộc {VALID_ACTIONS}, nhận được: {action!r}")
        eff = entry.get("effective_from")
        if isinstance(eff, str):
            eff_date = date.fromisoformat(eff)
        elif isinstance(eff, date):
            eff_date = eff
        else:
            raise ValueError("effective_from bắt buộc ở định dạng YYYY-MM-DD")
        specs.append(
            AmendmentSpec(
                amending=str(entry["amending"]),
                amended=str(entry["amended"]),
                article=str(entry["article"]) if entry.get("article") is not None else None,
                clause=str(entry["clause"]) if entry.get("clause") is not None else None,
                action=action,
                effective_from=eff_date,
                note=str(entry["note"]) if entry.get("note") else None,
            )
        )
    return specs


def apply_amendment(chunks: list[Any], spec: AmendmentSpec, amended_doc_id: int) -> int:
    """Đóng effective_to cho các chunk bị thay/bãi bỏ. Trả số chunk bị ảnh hưởng.

    `chunks` là ORM Chunk hoặc object bất kỳ có các thuộc tính doc_id, article,
    clause, effective_from, effective_to (duck-typing để test không cần DB).
    """
    if spec.action == "insert":
        return 0
    closed = 0
    for chunk in chunks:
        if chunk.doc_id != amended_doc_id:
            continue
        if spec.article is not None and chunk.article != spec.article:
            continue
        if spec.clause is not None and chunk.clause != spec.clause:
            continue
        if chunk.effective_to is not None:
            continue
        # Không chặn theo effective_from của chunk: sửa đổi có thể hồi tố
        # về trước ngày hiệu lực của văn bản bị sửa (vd NĐ 141/2026 hiệu lực
        # 01/01/2026 sửa NĐ 68/2026 hiệu lực 05/03/2026) — khi đó chunk cũ
        # không bao giờ có hiệu lực (effective_to < effective_from).
        chunk.effective_to = spec.effective_from
        closed += 1
    return closed

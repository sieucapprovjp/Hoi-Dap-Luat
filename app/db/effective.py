"""Lọc theo hiệu lực tại ngày D (M1).

Định nghĩa dùng chung cho `documents` và `chunks`:

    effective_from <= D AND (effective_to IS NULL OR D < effective_to)

Cận dưới đóng (ngày có hiệu lực thì đã áp dụng), cận trên mở (ngày hết hiệu
lực thì không còn áp dụng) — test ca biên ở tests/test_m1_schema.py khoá
hành vi này.
"""

from datetime import date

from sqlalchemy import and_, or_

from app.db.models import Chunk, Document


def is_effective(
    effective_from: date, effective_to: date | None, as_of: date
) -> bool:
    """ Bản thuần Python của điều kiện hiệu lực; dùng cho test/logic nội bộ."""
    return effective_from <= as_of and (effective_to is None or as_of < effective_to)


def effective_filter(model: type[Chunk] | type[Document], as_of: date):
    """Điều kiện SQLAlchemy tương đương `is_effective` cho truy vấn."""
    return and_(
        model.effective_from <= as_of,
        or_(model.effective_to.is_(None), as_of < model.effective_to),
    )

"""Sự kiện thống kê ẩn danh + tổng hợp k-anonymity (M6).

Event chỉ gồm ngày, partner_id, topic, group_id — không IP, không định danh
người dùng, không nội dung câu hỏi. Khi xem thống kê, mọi ô có số lượt
nhỏ hơn k (STATS_MIN_CELL_COUNT) bị ẩn hoàn toàn.
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.core.config import settings


@dataclass(frozen=True)
class EventRecord:
    day: date
    topic: str
    partner_id: int | None = None
    group_id: str | None = None

    def to_dict(self) -> dict:
        return {
            "day": self.day.isoformat(),
            "partner_id": self.partner_id,
            "topic": self.topic,
            "group_id": self.group_id,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EventRecord":
        return cls(
            day=date.fromisoformat(str(data["day"])),
            topic=str(data["topic"]),
            partner_id=data.get("partner_id"),
            group_id=data.get("group_id"),
        )


class FileEventStore:
    def __init__(self, path: Path | None = None):
        self.path = path or Path(settings.EVENTS_FILE)

    def append(self, event: EventRecord) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")

    def list(self, *, partner_id: int | None = None,
             date_from: date | None = None, date_to: date | None = None) -> list[EventRecord]:
        if not self.path.exists():
            return []
        events = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = EventRecord.from_dict(json.loads(line))
            if partner_id is not None and event.partner_id != partner_id:
                continue
            if date_from and event.day < date_from:
                continue
            if date_to and event.day > date_to:
                continue
            events.append(event)
        return events


class DbEventStore:
    def append(self, event: EventRecord) -> None:
        from app.db.models import Event
        from app.db.session import session_scope

        with session_scope() as session:
            session.add(
                Event(day=event.day, partner_id=event.partner_id,
                      topic=event.topic, group_id=event.group_id)
            )

    def list(self, *, partner_id: int | None = None,
             date_from: date | None = None, date_to: date | None = None) -> list[EventRecord]:
        from sqlalchemy import select

        from app.db.models import Event
        from app.db.session import session_scope

        stmt = select(Event)
        if partner_id is not None:
            stmt = stmt.where(Event.partner_id == partner_id)
        if date_from:
            stmt = stmt.where(Event.day >= date_from)
        if date_to:
            stmt = stmt.where(Event.day <= date_to)
        with session_scope() as session:
            return [
                EventRecord(day=r.day, topic=r.topic, partner_id=r.partner_id, group_id=r.group_id)
                for r in session.scalars(stmt)
            ]


def record_event(event: EventRecord) -> None:
    """Ghi sự kiện: DB trước, lỗi (chưa có DB/FK) thì xuống file. Không bao giờ ném ra ngoài."""
    try:
        DbEventStore().append(event)
    except Exception:
        try:
            FileEventStore().append(event)
        except Exception:
            pass


def list_events_for_stats(*, partner_id: int | None = None,
                          date_from: date | None = None,
                          date_to: date | None = None) -> list[EventRecord]:
    try:
        return DbEventStore().list(partner_id=partner_id, date_from=date_from, date_to=date_to)
    except Exception:
        return FileEventStore().list(partner_id=partner_id, date_from=date_from, date_to=date_to)


def aggregate_events(events: list[EventRecord], *, min_cell: int) -> dict:
    """Đếm theo (ngày, topic) và (ngày, nhóm doanh thu); ẩn ô < k."""
    by_topic: dict[str, dict[str, int]] = {}
    by_group: dict[str, dict[str, int]] = {}
    for event in events:
        day_key = event.day.isoformat()
        by_topic.setdefault(day_key, {})[event.topic] = by_topic.get(day_key, {}).get(event.topic, 0) + 1
        if event.group_id:
            by_group.setdefault(day_key, {})[event.group_id] = (
                by_group.get(day_key, {}).get(event.group_id, 0) + 1
            )

    def _suppress(table: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
        result: dict[str, dict[str, int]] = {}
        for day_key, cells in sorted(table.items()):
            visible = {name: count for name, count in sorted(cells.items()) if count >= min_cell}
            if visible:
                result[day_key] = visible
        return result

    return {
        "k": min_cell,
        "by_topic": _suppress(by_topic),
        "by_revenue_group": _suppress(by_group),
    }

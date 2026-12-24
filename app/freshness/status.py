"""Độ mới dữ liệu và vòng đời văn bản chờ duyệt (M5, bản đầy đủ chức năng).

`data_status` ba giá trị với thứ tự ưu tiên stale > pending_review > current:
- "stale" nếu now - last_checked_at > STALE_AFTER_DAYS (hoặc chưa từng kiểm
  tra trên một kho dữ liệu đã khởi tạo).
- "pending_review" nếu có pending_changes ở detected/triaged/in_review.
- "current" còn lại.

Hai kho lưu trữ cùng giao diện: DB (system_state + pending_changes) là kho
chính khi kết nối được; kho file (data/system_state.json) là dự phòng cho
dev/demo khi chưa có DB. Chưa từng khởi tạo kho nào (dev mới chạy) -> mặc
định "current" như M2, để không báo stale giả trước khi được cấu hình.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Protocol

from app.core.config import settings

DataStatus = Literal["current", "pending_review", "stale"]
PENDING_REVIEW_STATUSES = ("detected", "triaged", "in_review")
RULES_CHANGELOG_PATH = Path("rules/changelog.json")

_EMPTY_CONDITION = {
    "min_million_vnd_exclusive": None,
    "min_million_vnd_inclusive": None,
    "max_million_vnd_inclusive": None,
    "max_million_vnd_exclusive": None,
}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_data_status(
    *,
    last_checked_at: datetime | None,
    has_pending: bool,
    now: datetime,
    stale_after_days: int,
) -> DataStatus:
    """Hàm thuần quyết định data_status theo đúng thứ tự ưu tiên của M5."""
    if last_checked_at is None:
        return "stale"
    if (_aware(now) - _aware(last_checked_at)).days > stale_after_days or (
        _aware(now) - _aware(last_checked_at)
    ).total_seconds() > stale_after_days * 86400:
        return "stale"
    if has_pending:
        return "pending_review"
    return "current"


@dataclass
class PendingRecord:
    id: int
    so_hieu: str
    source_url: str | None
    detected_at: datetime
    status: str = "detected"
    high_impact: bool = False
    proposal: dict | None = None
    approvals: list[str] = field(default_factory=list)
    decided_at: datetime | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "so_hieu": self.so_hieu,
            "source_url": self.source_url,
            "detected_at": _aware(self.detected_at).isoformat(),
            "status": self.status,
            "high_impact": self.high_impact,
            "proposal": self.proposal,
            "approvals": list(self.approvals),
            "decided_at": _aware(self.decided_at).isoformat() if self.decided_at else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PendingRecord":
        return cls(
            id=int(data["id"]),
            so_hieu=str(data["so_hieu"]),
            source_url=data.get("source_url"),
            detected_at=_aware(datetime.fromisoformat(data["detected_at"])),
            status=str(data.get("status") or "detected"),
            high_impact=bool(data.get("high_impact")),
            proposal=data.get("proposal"),
            approvals=list(data.get("approvals") or []),
            decided_at=(
                _aware(datetime.fromisoformat(data["decided_at"]))
                if data.get("decided_at")
                else None
            ),
        )


class FreshnessStore(Protocol):
    def is_uninitialized(self) -> bool: ...
    def get_last_checked_at(self) -> datetime | None: ...
    def set_last_checked_at(self, at: datetime) -> None: ...
    def list_pending(self) -> list[PendingRecord]: ...
    def get_pending(self, pending_id: int) -> PendingRecord | None: ...
    def add_pending(self, so_hieu: str, source_url: str | None, high_impact: bool, now: datetime) -> PendingRecord: ...
    def save_pending(self, record: PendingRecord) -> None: ...
    def append_changelog(self, entry: dict) -> None: ...


class FileFreshnessStore:
    def __init__(self, path: Path | None = None):
        self.path = path or Path(settings.SYSTEM_STATE_FILE)

    def _load(self) -> dict:
        if not self.path.exists():
            return {"last_checked_at": None, "pending": [], "changelog": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def is_uninitialized(self) -> bool:
        return not self.path.exists()

    def get_last_checked_at(self) -> datetime | None:
        raw = self._load().get("last_checked_at")
        return _aware(datetime.fromisoformat(raw)) if raw else None

    def set_last_checked_at(self, at: datetime) -> None:
        data = self._load()
        data["last_checked_at"] = _aware(at).isoformat()
        self._save(data)

    def list_pending(self) -> list[PendingRecord]:
        return [PendingRecord.from_dict(d) for d in self._load().get("pending", [])]

    def get_pending(self, pending_id: int) -> PendingRecord | None:
        for record in self.list_pending():
            if record.id == pending_id:
                return record
        return None

    def add_pending(self, so_hieu, source_url, high_impact, now) -> PendingRecord:
        data = self._load()
        next_id = max([int(d["id"]) for d in data.get("pending", [])], default=0) + 1
        record = PendingRecord(
            id=next_id, so_hieu=so_hieu, source_url=source_url,
            detected_at=_aware(now), high_impact=high_impact,
        )
        data.setdefault("pending", []).append(record.to_dict())
        self._save(data)
        return record

    def save_pending(self, record: PendingRecord) -> None:
        data = self._load()
        items = data.setdefault("pending", [])
        for i, entry in enumerate(items):
            if int(entry["id"]) == record.id:
                items[i] = record.to_dict()
                break
        else:
            items.append(record.to_dict())
        self._save(data)

    def append_changelog(self, entry: dict) -> None:
        data = self._load()
        data.setdefault("changelog", []).append(entry)
        self._save(data)


class DbFreshnessStore:
    """Kho DB: system_state (last_checked_at) + pending_changes + changelog."""

    def ping(self) -> None:
        from sqlalchemy import text

        from app.db.session import get_engine

        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    def is_uninitialized(self) -> bool:
        return False  # DB truy vấn được tức đã khởi tạo; chưa checked -> stale

    def get_last_checked_at(self) -> datetime | None:
        from sqlalchemy import select

        from app.db.models import SystemState
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.get(SystemState, "last_checked_at")
            if row is None:
                return None
            raw = (row.value_json or {}).get("at")
            return _aware(datetime.fromisoformat(raw)) if raw else None

    def set_last_checked_at(self, at: datetime) -> None:
        from app.db.models import SystemState
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.get(SystemState, "last_checked_at")
            if row is None:
                session.add(SystemState(key="last_checked_at", value_json={"at": _aware(at).isoformat()}))
            else:
                row.value_json = {"at": _aware(at).isoformat()}

    @staticmethod
    def _to_record(row) -> PendingRecord:
        approvals = (row.approvals_json or {}).get("reviewers", []) if isinstance(row.approvals_json, dict) else []
        return PendingRecord(
            id=row.id, so_hieu=row.so_hieu, source_url=row.source_url,
            detected_at=_aware(row.detected_at), status=row.status,
            high_impact=row.high_impact, proposal=row.proposal_json,
            approvals=list(approvals), decided_at=row.decided_at,
        )

    def list_pending(self) -> list[PendingRecord]:
        from sqlalchemy import select

        from app.db.models import PendingChange
        from app.db.session import session_scope

        with session_scope() as session:
            rows = list(session.scalars(select(PendingChange).order_by(PendingChange.id)))
            return [self._to_record(r) for r in rows]

    def get_pending(self, pending_id: int) -> PendingRecord | None:
        from app.db.models import PendingChange
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.get(PendingChange, pending_id)
            return self._to_record(row) if row else None

    def add_pending(self, so_hieu, source_url, high_impact, now) -> PendingRecord:
        from app.db.models import PendingChange
        from app.db.session import session_scope

        with session_scope() as session:
            row = PendingChange(so_hieu=so_hieu, source_url=source_url, high_impact=high_impact, status="detected")
            session.add(row)
            session.flush()
            return self._to_record(row)

    def save_pending(self, record: PendingRecord) -> None:
        from app.db.models import PendingChange
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.get(PendingChange, record.id)
            if row is None:
                return
            row.status = record.status
            row.proposal_json = record.proposal
            row.approvals_json = {"reviewers": list(record.approvals)}
            row.decided_at = record.decided_at

    def append_changelog(self, entry: dict) -> None:
        from app.db.models import ChangelogEntry
        from app.db.session import session_scope

        with session_scope() as session:
            session.add(
                ChangelogEntry(
                    release_id=settings.RELEASE_ID,
                    released_on=date_from_iso(entry.get("effective_from")) or datetime.now(timezone.utc).date(),
                    doc_ref=entry.get("doc_ref"),
                    summary_vi=str(entry.get("summary_vi") or ""),
                )
            )


def date_from_iso(value):
    from datetime import date

    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def get_store() -> FreshnessStore:
    mode = settings.FRESHNESS_STORE.lower()
    if mode == "file":
        return FileFreshnessStore()
    if mode == "db":
        return DbFreshnessStore()
    db_store = DbFreshnessStore()
    try:
        db_store.ping()
        return db_store
    except Exception:
        return FileFreshnessStore()


def _now(now: datetime | None) -> datetime:
    return _aware(now) if now else datetime.now(timezone.utc)


def get_data_status(store: FreshnessStore | None = None, now: datetime | None = None) -> DataStatus:
    resolved = store or get_store()
    if resolved.is_uninitialized():
        return "current"  # dev mặc định của M2, trước khi kho trạng thái được khởi tạo
    current = _now(now)
    has_pending = any(p.status in PENDING_REVIEW_STATUSES for p in resolved.list_pending())
    return compute_data_status(
        last_checked_at=resolved.get_last_checked_at(),
        has_pending=has_pending,
        now=current,
        stale_after_days=settings.STALE_AFTER_DAYS,
    )


def get_status_payload(store: FreshnessStore | None = None, now: datetime | None = None) -> dict:
    resolved = store or get_store()
    current = _now(now)
    last_checked = None if resolved.is_uninitialized() else resolved.get_last_checked_at()
    pending = [
        {"so_hieu": p.so_hieu, "detected_at": _aware(p.detected_at).isoformat()}
        for p in resolved.list_pending()
        if p.status in PENDING_REVIEW_STATUSES
    ] if not resolved.is_uninitialized() else []
    return {
        "data_status": get_data_status(resolved, current),
        "updated_at": (last_checked or current).isoformat(),
        "last_checked_at": last_checked.isoformat() if last_checked else None,
        "pending": pending,
    }


def touch_checked(store: FreshnessStore | None = None, now: datetime | None = None) -> datetime:
    resolved = store or get_store()
    at = _now(now)
    resolved.set_last_checked_at(at)
    return at


def add_pending(so_hieu: str, source_url: str | None, high_impact: bool,
                store: FreshnessStore | None = None, now: datetime | None = None) -> PendingRecord:
    return (store or get_store()).add_pending(so_hieu, source_url, high_impact, _now(now))


def _require_pending(store: FreshnessStore, pending_id: int) -> PendingRecord:
    record = store.get_pending(pending_id)
    if record is None:
        raise LookupError(f"Không có pending_changes id={pending_id}")
    return record


TRIAGE_SYSTEM_PROMPT = (
    "Bạn phân tích một văn bản chính sách mới chờ duyệt. Chỉ đề xuất, không áp dụng thay đổi. "
    "Trả JSON với các khóa: in_scope (bool), amends (danh sách điều/khoản bị sửa nếu nhận ra), "
    "effective_from (YYYY-MM-DD hoặc null), affected_rules (danh sách id mục quy tắc bị ảnh hưởng nếu nhận ra), "
    "condition (điều kiện doanh thu dạng min/max triệu đồng hoặc null), summary_vi (tóm tắt ngắn)."
)


async def triage_pending(pending_id: int, store: FreshnessStore | None = None, llm=None) -> PendingRecord:
    """LLM chỉ đề xuất vào proposal; không tự áp dụng bất kỳ thay đổi nào."""
    from app.llm.interface import get_llm_client

    resolved = store or get_store()
    record = _require_pending(resolved, pending_id)
    client = llm or get_llm_client()
    output = await client.complete_json(
        TRIAGE_SYSTEM_PROMPT,
        f"Văn bản so_hieu={record.so_hieu} source_url={record.source_url} high_impact={record.high_impact}. "
        "Hãy đề xuất phạm vi, điều bị sửa, ngày hiệu lực và mục quy tắc ảnh hưởng.",
    )
    keys = {"in_scope", "amends", "effective_from", "affected_rules", "condition", "summary_vi"}
    record.proposal = output if keys & set(output.keys()) else {"raw": output}
    record.status = "triaged"
    resolved.save_pending(record)
    return record


def _append_rules_changelog(entry: dict, changelog_path: Path) -> None:
    entries = []
    if changelog_path.is_file():
        entries = json.loads(changelog_path.read_text(encoding="utf-8"))
    entries.append(entry)
    changelog_path.parent.mkdir(parents=True, exist_ok=True)
    changelog_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def approve_pending(
    pending_id: int,
    reviewer: str,
    store: FreshnessStore | None = None,
    now: datetime | None = None,
    changelog_path: Path = RULES_CHANGELOG_PATH,
) -> PendingRecord:
    """Duyệt văn bản chờ. high_impact cần 2 reviewer khác nhau mới approved.

    Khi approved: ghi changelog trong kho + rules/changelog.json. Hệ thống
    KHÔNG tự sửa rules.json hay nạp văn bản — người duyệt phải tự làm các
    bước đó (CLI nhắc lại điều này).
    """
    resolved = store or get_store()
    record = _require_pending(resolved, pending_id)
    if record.status == "approved":
        return record
    if reviewer not in record.approvals:
        record.approvals.append(reviewer)
    required = 2 if record.high_impact else 1
    if len(set(record.approvals)) < required:
        record.status = "in_review"
        resolved.save_pending(record)
        return record

    current = _now(now)
    record.status = "approved"
    record.decided_at = current
    resolved.save_pending(record)

    proposal = record.proposal or {}
    entry = {
        "id": f"pending-{record.id}",
        "effective_from": str(proposal.get("effective_from") or current.date().isoformat()),
        "summary_vi": str(
            proposal.get("summary_vi")
            or f"Văn bản {record.so_hieu} đã được duyệt qua quy trình pending_changes."
        ),
        "verified": False,
        "doc_ref": record.so_hieu,
        "todo": "Người duyệt phải tự cập nhật rules/rules.json và nạp văn bản qua M3; hệ thống không tự sửa quy tắc.",
        "condition": proposal.get("condition") or dict(_EMPTY_CONDITION),
    }
    resolved.append_changelog(entry)
    _append_rules_changelog(entry, Path(changelog_path))
    return record


def reject_pending(pending_id: int, store: FreshnessStore | None = None,
                   now: datetime | None = None) -> PendingRecord:
    resolved = store or get_store()
    record = _require_pending(resolved, pending_id)
    record.status = "rejected"
    record.decided_at = _now(now)
    resolved.save_pending(record)
    return record

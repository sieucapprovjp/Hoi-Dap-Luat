"""Kho đối tác M6: API key chỉ lưu bản băm SHA-256, khoá rõ chỉ hiện một lần khi tạo."""

import hashlib
import json
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.core.config import settings


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


@dataclass
class PartnerRecord:
    id: int
    name: str
    api_key_hash: str
    allowed_origins: list[str] = field(default_factory=list)
    color: str | None = None
    logo_url: str | None = None
    rate_limit_per_min: int = 60
    active: bool = True

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "api_key_hash": self.api_key_hash,
            "allowed_origins": list(self.allowed_origins),
            "color": self.color,
            "logo_url": self.logo_url,
            "rate_limit_per_min": self.rate_limit_per_min,
            "active": self.active,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PartnerRecord":
        return cls(
            id=int(data["id"]),
            name=str(data["name"]),
            api_key_hash=str(data["api_key_hash"]),
            allowed_origins=list(data.get("allowed_origins") or []),
            color=data.get("color"),
            logo_url=data.get("logo_url"),
            rate_limit_per_min=int(data.get("rate_limit_per_min") or 60),
            active=bool(data.get("active", True)),
        )


class PartnerStore(Protocol):
    def add(self, record: PartnerRecord) -> PartnerRecord: ...
    def get_by_id(self, partner_id: int) -> PartnerRecord | None: ...
    def get_by_hash(self, api_key_hash: str) -> PartnerRecord | None: ...
    def list_all(self) -> list[PartnerRecord]: ...


class FilePartnerStore:
    def __init__(self, path: Path | None = None):
        self.path = path or Path(settings.PARTNERS_FILE)

    def _load(self) -> dict:
        if not self.path.exists():
            return {"next_id": 1, "partners": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add(self, record: PartnerRecord) -> PartnerRecord:
        data = self._load()
        record.id = int(data.get("next_id", 1))
        data["next_id"] = record.id + 1
        data.setdefault("partners", []).append(record.to_dict())
        self._save(data)
        return record

    def get_by_id(self, partner_id: int) -> PartnerRecord | None:
        for item in self._load().get("partners", []):
            if int(item["id"]) == partner_id:
                return PartnerRecord.from_dict(item)
        return None

    def get_by_hash(self, api_key_hash: str) -> PartnerRecord | None:
        for item in self._load().get("partners", []):
            if item.get("api_key_hash") == api_key_hash:
                return PartnerRecord.from_dict(item)
        return None

    def list_all(self) -> list[PartnerRecord]:
        return [PartnerRecord.from_dict(d) for d in self._load().get("partners", [])]


class DbPartnerStore:
    def ping(self) -> None:
        from sqlalchemy import text

        from app.db.session import get_engine

        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))

    @staticmethod
    def _to_record(row) -> PartnerRecord:
        return PartnerRecord(
            id=row.id, name=row.name, api_key_hash=row.api_key_hash,
            allowed_origins=list(row.allowed_origins or []), color=row.color,
            logo_url=row.logo_url, rate_limit_per_min=row.rate_limit_per_min,
            active=row.active,
        )

    def add(self, record: PartnerRecord) -> PartnerRecord:
        from app.db.models import Partner
        from app.db.session import session_scope

        with session_scope() as session:
            row = Partner(
                name=record.name, api_key_hash=record.api_key_hash,
                allowed_origins=list(record.allowed_origins), color=record.color,
                logo_url=record.logo_url, rate_limit_per_min=record.rate_limit_per_min,
                active=record.active,
            )
            session.add(row)
            session.flush()
            return self._to_record(row)

    def get_by_id(self, partner_id: int) -> PartnerRecord | None:
        from app.db.models import Partner
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.get(Partner, partner_id)
            return self._to_record(row) if row else None

    def get_by_hash(self, api_key_hash: str) -> PartnerRecord | None:
        from sqlalchemy import select

        from app.db.models import Partner
        from app.db.session import session_scope

        with session_scope() as session:
            row = session.scalar(select(Partner).where(Partner.api_key_hash == api_key_hash))
            return self._to_record(row) if row else None

    def list_all(self) -> list[PartnerRecord]:
        from sqlalchemy import select

        from app.db.models import Partner
        from app.db.session import session_scope

        with session_scope() as session:
            return [self._to_record(r) for r in session.scalars(select(Partner))]


def get_partner_store() -> PartnerStore:
    mode = settings.PARTNER_STORE.lower()
    if mode == "file":
        return FilePartnerStore()
    if mode == "db":
        return DbPartnerStore()
    store = DbPartnerStore()
    try:
        store.ping()
        return store
    except Exception:
        return FilePartnerStore()


def create_partner(
    store: PartnerStore,
    *,
    name: str,
    allowed_origins: list[str] | None = None,
    color: str | None = None,
    logo_url: str | None = None,
    rate_limit_per_min: int = 60,
) -> tuple[PartnerRecord, str]:
    """Tạo đối tác và trả (bản ghi, khoá rõ). Khoá rõ chỉ được trả đúng một lần ở đây."""
    raw_key = "rl_" + secrets.token_urlsafe(24)
    record = PartnerRecord(
        id=0,
        name=name,
        api_key_hash=hash_key(raw_key),
        allowed_origins=list(allowed_origins or []),
        color=color,
        logo_url=logo_url,
        rate_limit_per_min=rate_limit_per_min,
        active=True,
    )
    return store.add(record), raw_key

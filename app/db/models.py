"""Schema M1: các bảng Postgres + pgvector cho Rõ Luật.

Tên cột/bảng bằng tiếng Anh; giá trị nội dung (title, content...) bằng tiếng Việt.
Bảng `events` cố ý không có cột IP, user-id hay nội dung câu hỏi (xem AGENTS.md
nguyên tắc 6) — test kiến trúc trong tests/test_m1_schema.py khoá điều này.

Enum dạng chuỗi + CHECK constraint thay vì native ENUM của Postgres để
migration đảo ngược (downgrade) đơn giản và đổi tập giá trị chỉ cần sửa constraint.
"""

from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.core.config import settings

DOCUMENT_STATUSES = ("active", "superseded", "repealed")
AMENDMENT_ACTIONS = ("replace", "repeal", "insert")
PENDING_STATUSES = ("detected", "triaged", "in_review", "approved", "rejected")


class Base(DeclarativeBase):
    pass


def _created_at() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'superseded', 'repealed')", name="ck_documents_status"
        ),
        Index("ix_documents_effective_from", "effective_from"),
        Index("ix_documents_effective_to", "effective_to"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    so_hieu: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str | None] = mapped_column(String(64))
    issued_on: Mapped[date | None] = mapped_column(Date)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    source_url: Mapped[str | None] = mapped_column(String(2048))
    file_sha256: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    has_digital_signature: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = _created_at()

    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document")


class Chunk(Base):
    """Một Điều/Khoản của văn bản. `verified=false` cho tới khi con người duyệt (M3)."""

    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_effective_from", "effective_from"),
        Index("ix_chunks_effective_to", "effective_to"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path_text: Mapped[str | None] = mapped_column(Text)
    article: Mapped[str | None] = mapped_column(String(32))
    clause: Mapped[str | None] = mapped_column(String(32))
    point: Mapped[str | None] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_norm: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBED_DIM))
    embed_model: Mapped[str | None] = mapped_column(String(128))
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    release_id: Mapped[str | None] = mapped_column(String(64))

    document: Mapped[Document] = relationship(back_populates="chunks")


class Amendment(Base):
    __tablename__ = "amendments"
    __table_args__ = (
        CheckConstraint(
            "action IN ('replace', 'repeal', 'insert')", name="ck_amendments_action"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    amending_doc_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id"), nullable=False
    )
    amended_doc_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False)
    amended_article: Mapped[str | None] = mapped_column(String(32))
    amended_clause: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


class PendingChange(Base):
    __tablename__ = "pending_changes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('detected', 'triaged', 'in_review', 'approved', 'rejected')",
            name="ck_pending_changes_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    so_hieu: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="detected")
    high_impact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    proposal_json: Mapped[dict | None] = mapped_column(JSONB)
    approvals_json: Mapped[dict | None] = mapped_column(JSONB)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChangelogEntry(Base):
    __tablename__ = "changelog"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    release_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    released_on: Mapped[date] = mapped_column(Date, nullable=False)
    doc_ref: Mapped[str | None] = mapped_column(String(64))
    summary_vi: Mapped[str] = mapped_column(Text, nullable=False)


class Event(Base):
    """Thống kê ẩn danh: chỉ ngày, đối tác, topic, nhóm doanh thu.

    Cố ý không có cột định danh/hỏi đáp nguyên văn.
    """

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))
    topic: Mapped[str] = mapped_column(String(128), nullable=False)
    group_id: Mapped[str | None] = mapped_column(String(16))


class Partner(Base):
    __tablename__ = "partners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    # Chỉ lưu bản băm của API key, không bao giờ lưu khoá rõ (M6).
    api_key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    allowed_origins: Mapped[list[str]] = mapped_column(ARRAY(String(2048)), nullable=False)
    color: Mapped[str | None] = mapped_column(String(32))
    logo_url: Mapped[str | None] = mapped_column(String(2048))
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    release_id: Mapped[str | None] = mapped_column(String(64))
    summary_json: Mapped[dict | None] = mapped_column(JSONB)


class SystemState(Base):
    __tablename__ = "system_state"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

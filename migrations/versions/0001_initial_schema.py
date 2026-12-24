"""Initial schema (M1): documents, chunks, amendments, pending_changes,
changelog, events, partners, eval_runs, system_state + pgvector/unaccent.

Revision ID: 0001
Revises:
Create Date: 2026 (post-hackathon baseline)
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from app.core.config import settings

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute('CREATE EXTENSION IF NOT EXISTS unaccent')

    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("so_hieu", sa.String(length=64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("doc_type", sa.String(length=64), nullable=True),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("file_sha256", sa.String(length=64), nullable=True),
        sa.Column("has_digital_signature", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'superseded', 'repealed')", name="ck_documents_status"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("file_sha256"),
    )
    op.create_index("ix_documents_so_hieu", "documents", ["so_hieu"], unique=False)
    op.create_index("ix_documents_effective_from", "documents", ["effective_from"], unique=False)
    op.create_index("ix_documents_effective_to", "documents", ["effective_to"], unique=False)

    op.create_table(
        "partners",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("api_key_hash", sa.String(length=64), nullable=False),
        sa.Column("allowed_origins", postgresql.ARRAY(sa.String(length=2048)), nullable=False),
        sa.Column("color", sa.String(length=32), nullable=True),
        sa.Column("logo_url", sa.String(length=2048), nullable=True),
        sa.Column("rate_limit_per_min", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("api_key_hash"),
    )

    op.create_table(
        "chunks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("doc_id", sa.Integer(), nullable=False),
        sa.Column("path_text", sa.Text(), nullable=True),
        sa.Column("article", sa.String(length=32), nullable=True),
        sa.Column("clause", sa.String(length=32), nullable=True),
        sa.Column("point", sa.String(length=32), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_norm", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(settings.EMBED_DIM), nullable=True),
        sa.Column("embed_model", sa.String(length=128), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("release_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["doc_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chunks_doc_id", "chunks", ["doc_id"], unique=False)
    op.create_index("ix_chunks_effective_from", "chunks", ["effective_from"], unique=False)
    op.create_index("ix_chunks_effective_to", "chunks", ["effective_to"], unique=False)
    # Full-text trên bản không dấu và vector trên embedding.
    # HNSW không cần dữ liệu huấn luyện như ivfflat khi bảng còn trống.
    op.execute(
        "CREATE INDEX ix_chunks_content_norm_fts "
        "ON chunks USING GIN (to_tsvector('simple', content_norm))"
    )
    op.execute(
        "CREATE INDEX ix_chunks_embedding_hnsw "
        "ON chunks USING hnsw (embedding vector_cosine_ops)"
    )

    op.create_table(
        "amendments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("amending_doc_id", sa.Integer(), nullable=False),
        sa.Column("amended_doc_id", sa.Integer(), nullable=False),
        sa.Column("amended_article", sa.String(length=32), nullable=True),
        sa.Column("amended_clause", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "action IN ('replace', 'repeal', 'insert')", name="ck_amendments_action"
        ),
        sa.ForeignKeyConstraint(["amending_doc_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(["amended_doc_id"], ["documents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "pending_changes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("so_hieu", sa.String(length=64), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("high_impact", sa.Boolean(), nullable=False),
        sa.Column("proposal_json", postgresql.JSONB(), nullable=True),
        sa.Column("approvals_json", postgresql.JSONB(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('detected', 'triaged', 'in_review', 'approved', 'rejected')",
            name="ck_pending_changes_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pending_changes_so_hieu", "pending_changes", ["so_hieu"], unique=False)

    op.create_table(
        "changelog",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("release_id", sa.String(length=64), nullable=False),
        sa.Column("released_on", sa.Date(), nullable=False),
        sa.Column("doc_ref", sa.String(length=64), nullable=True),
        sa.Column("summary_vi", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_changelog_release_id", "changelog", ["release_id"], unique=False)

    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("partner_id", sa.Integer(), nullable=True),
        sa.Column("topic", sa.String(length=128), nullable=False),
        sa.Column("group_id", sa.String(length=16), nullable=True),
        sa.ForeignKeyConstraint(["partner_id"], ["partners.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_events_day", "events", ["day"], unique=False)

    op.create_table(
        "eval_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "run_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("release_id", sa.String(length=64), nullable=True),
        sa.Column("summary_json", postgresql.JSONB(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "system_state",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("value_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_chunks_content_norm_fts")
    op.drop_table("events")
    op.drop_table("eval_runs")
    op.drop_table("system_state")
    op.drop_table("changelog")
    op.drop_table("pending_changes")
    op.drop_table("amendments")
    op.drop_table("chunks")
    op.drop_table("partners")
    op.drop_table("documents")
    # Giữ nguyên extension vector/unaccent khi downgrade: extension là tài nguyên
    # cấp cơ sở dữ liệu, xoá đi có thể ảnh hưởng bảng ngoài phạm vi migration này.

"""Initial persistent document and analysis schema.

Keep this revision self-contained: historical migrations must not import the
current ORM metadata, because later model changes must not rewrite old schema
history or make an old downgrade drop newly-added tables.
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial_persistence"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"])
    op.create_index("ix_documents_created_at", "documents", ["created_at"])

    op.create_table(
        "analyses",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("top_n", sa.Integer(), nullable=False),
        sa.Column("diversity", sa.Float(), nullable=False),
        sa.Column("processing_time_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_analyses_created_at", "analyses", ["created_at"])
    op.create_index("ix_analyses_method_created", "analyses", ["method", "created_at"])
    op.create_index("ix_analyses_document_id", "analyses", ["document_id"])

    op.create_table(
        "keywords",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("analysis_id", sa.Integer(), sa.ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("keyword", sa.String(length=500), nullable=False),
        sa.Column("normalized_keyword", sa.String(length=500), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.UniqueConstraint("analysis_id", "normalized_keyword", name="uq_keywords_analysis_normalized"),
    )
    op.create_index("ix_keywords_normalized_keyword", "keywords", ["normalized_keyword"])

    op.create_table(
        "collections",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_collections_created_at", "collections", ["created_at"])

    op.create_table(
        "collection_documents",
        sa.Column("collection_id", sa.Integer(), sa.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "intelligence_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("analysis_id", sa.Integer(), sa.ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_intelligence_analysis_kind", "intelligence_results", ["analysis_id", "kind"])
    op.create_index("ix_intelligence_kind_created", "intelligence_results", ["kind", "created_at"])


def downgrade():
    # Drop only objects introduced by this revision, in dependency order.
    op.drop_index("ix_intelligence_kind_created", table_name="intelligence_results")
    op.drop_index("ix_intelligence_analysis_kind", table_name="intelligence_results")
    op.drop_table("intelligence_results")
    op.drop_table("collection_documents")
    op.drop_index("ix_collections_created_at", table_name="collections")
    op.drop_table("collections")
    op.drop_index("ix_keywords_normalized_keyword", table_name="keywords")
    op.drop_table("keywords")
    op.drop_index("ix_analyses_document_id", table_name="analyses")
    op.drop_index("ix_analyses_method_created", table_name="analyses")
    op.drop_index("ix_analyses_created_at", table_name="analyses")
    op.drop_table("analyses")
    op.drop_index("ix_documents_created_at", table_name="documents")
    op.drop_index("ix_documents_content_hash", table_name="documents")
    op.drop_table("documents")

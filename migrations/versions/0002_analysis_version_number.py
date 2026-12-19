"""Add explicit, unique per-document analysis version numbers.

Revision ID: 0002_analysis_version_number
Revises: 0001_initial_persistence
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_analysis_version_number"
down_revision = "0001_initial_persistence"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("analyses", sa.Column("version_number", sa.Integer(), nullable=True))
    op.execute(sa.text("""
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY document_id
                       ORDER BY created_at ASC, id ASC
                   ) AS version_number
            FROM analyses
        )
        UPDATE analyses AS analysis
        SET version_number = ranked.version_number
        FROM ranked
        WHERE analysis.id = ranked.id
    """))
    op.alter_column("analyses", "version_number", nullable=False)
    op.create_unique_constraint(
        "uq_analyses_document_version",
        "analyses",
        ["document_id", "version_number"],
    )


def downgrade():
    op.drop_constraint("uq_analyses_document_version", "analyses", type_="unique")
    op.drop_column("analyses", "version_number")

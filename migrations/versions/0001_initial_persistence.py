"""Initial document and analysis persistence schema."""
from alembic import op
from persistence.models import Base

revision = "0001_initial_persistence"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade():
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)

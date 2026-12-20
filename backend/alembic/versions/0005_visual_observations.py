"""Store per-frame descriptions produced by Qwen."""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('inspections', sa.Column('visual_observations', sa.JSON(), nullable=True))


def downgrade():
    op.drop_column('inspections', 'visual_observations')

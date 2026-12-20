"""Store prepared media metadata."""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('inspections', sa.Column('media_metadata', sa.JSON(), nullable=True))


def downgrade():
    op.drop_column('inspections', 'media_metadata')

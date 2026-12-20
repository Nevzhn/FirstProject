"""Explicit documentation profile and structured checklist data."""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('inspections', sa.Column('documentation_profile', sa.String(100), nullable=True))
    op.add_column('checklists', sa.Column('data', sa.JSON(), nullable=True))


def downgrade():
    op.drop_column('checklists', 'data')
    op.drop_column('inspections', 'documentation_profile')

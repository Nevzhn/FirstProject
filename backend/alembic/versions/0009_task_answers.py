"""Persist explicit answers to documentation checklist tasks."""
from alembic import op
import sqlalchemy as sa
revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('task_answers',
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), primary_key=True),
        sa.Column('task_key', sa.String(64), primary_key=True),
        sa.Column('state', sa.JSON(), nullable=False))


def downgrade():
    op.drop_table('task_answers')

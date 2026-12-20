"""Durable followup state and additional recording links."""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('followups',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), nullable=False),
        sa.Column('task_key', sa.String(64), nullable=False),
        sa.Column('state', sa.JSON(), nullable=False),
        sa.UniqueConstraint('inspection_id', 'task_key', name='uq_followup_task'))
    op.create_index('ix_followups_inspection_id', 'followups', ['inspection_id'])
    op.create_table('followup_materials',
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), primary_key=True),
        sa.Column('followup_id', sa.String(36), sa.ForeignKey('followups.id'), nullable=False))
    op.create_index('ix_followup_materials_followup_id', 'followup_materials', ['followup_id'])


def downgrade():
    op.drop_table('followup_materials')
    op.drop_table('followups')

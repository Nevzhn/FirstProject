"""Transactional outbox and processing attempts."""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('inspections', sa.Column('attempts', sa.Integer(), server_default='0', nullable=False))
    op.create_table(
        'outbox_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), nullable=False),
        sa.Column('destination', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True)),
    )
    op.create_index('ix_outbox_messages_published_at', 'outbox_messages', ['published_at'])


def downgrade():
    op.drop_table('outbox_messages')
    op.drop_column('inspections', 'attempts')

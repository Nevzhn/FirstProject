"""Persist current processing stage and completed frame counts."""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'


def upgrade():
    op.add_column('inspections', sa.Column('processing_stage', sa.String(32), nullable=False, server_default='queued'))
    for field in ('processed_frames', 'total_frames'):
        op.add_column('inspections', sa.Column(field, sa.Integer(), nullable=False, server_default='0'))
    op.execute("""UPDATE inspections SET processing_stage = CASE status
                WHEN 'COMPLETED' THEN 'completed' WHEN 'FAILED' THEN 'failed'
                WHEN 'PROCESSING' THEN 'extracting_media' ELSE 'queued' END""")


def downgrade():
    for field in ('processing_stage', 'processed_frames', 'total_frames'):
        op.drop_column('inspections', field)

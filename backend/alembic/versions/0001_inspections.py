"""Create inspections and checklists."""
from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'inspections',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('status', sa.Enum('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED', name='inspectionstatus'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('performed_at', sa.DateTime(timezone=True)),
        sa.Column('duration_seconds', sa.Float()),
        sa.Column('prosthesis_model', sa.String(255)),
        sa.Column('file_key', sa.String(255), nullable=False),
        sa.Column('original_filename', sa.String(255), nullable=False),
        sa.Column('error', sa.Text()),
    )
    op.create_table(
        'checklists',
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), primary_key=True),
        sa.Column('text', sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table('checklists')
    op.drop_table('inspections')
    sa.Enum(name='inspectionstatus').drop(op.get_bind())

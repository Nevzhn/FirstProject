"""Move linked material inspections to recordings, keeping UUIDs and files."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM

revision = '0010'
down_revision = '0009'


def upgrade():
    op.create_table('recordings',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), nullable=False),
        sa.Column('followup_id', sa.String(36), sa.ForeignKey('followups.id')),
        sa.Column('file_key', sa.String(255), nullable=False),
        sa.Column('original_filename', sa.String(255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', ENUM(name='inspectionstatus', create_type=False), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('duration_seconds', sa.Float()),
        sa.Column('media_metadata', sa.JSON()),
        sa.Column('error', sa.Text()),
        sa.Column('legacy', sa.JSON()))
    op.create_index('ix_recordings_inspection_id', 'recordings', ['inspection_id'])
    op.add_column('outbox_messages', sa.Column('recording_id', sa.String(36), sa.ForeignKey('recordings.id')))
    # Only explicitly linked answers move. Archive their full original rows for downgrade.
    op.execute("""
        INSERT INTO recordings (id, inspection_id, followup_id, file_key, original_filename,
                                created_at, status, attempts, duration_seconds, media_metadata, error, legacy)
        SELECT i.id, COALESCE(f.inspection_id, i.id), m.followup_id, i.file_key, i.original_filename,
               i.created_at, i.status, i.attempts, i.duration_seconds, i.media_metadata, i.error,
               CASE WHEN f.id IS NOT NULL THEN json_build_object('inspection', row_to_json(i),
                                                                'checklist', row_to_json(c)) END
        FROM inspections i LEFT JOIN followup_materials m ON m.inspection_id=i.id
        LEFT JOIN followups f ON f.id=m.followup_id LEFT JOIN checklists c ON c.inspection_id=i.id
    """)
    op.execute("""UPDATE outbox_messages o SET recording_id=r.id, inspection_id=r.inspection_id
                  FROM recordings r WHERE o.inspection_id=r.id AND r.followup_id IS NOT NULL""")
    op.execute('DELETE FROM checklists c USING followup_materials m WHERE c.inspection_id=m.inspection_id')
    op.drop_table('followup_materials')
    op.execute('DELETE FROM inspections i USING recordings r WHERE i.id=r.id AND r.followup_id IS NOT NULL')


def downgrade():
    op.execute("""
        INSERT INTO inspections
        SELECT (json_populate_record(NULL::inspections,
            (COALESCE((r.legacy->'inspection')::jsonb, '{}'::jsonb) ||
             (to_jsonb(r) - 'legacy' - 'inspection_id' - 'followup_id'))::json)).*
        FROM recordings r WHERE r.followup_id IS NOT NULL
    """)
    op.execute("""INSERT INTO checklists
                  SELECT (json_populate_record(NULL::checklists, legacy->'checklist')).*
                  FROM recordings WHERE legacy->'checklist'->>'inspection_id' IS NOT NULL""")
    op.create_table('followup_materials',
        sa.Column('inspection_id', sa.String(36), sa.ForeignKey('inspections.id'), primary_key=True),
        sa.Column('followup_id', sa.String(36), sa.ForeignKey('followups.id'), nullable=False))
    op.create_index('ix_followup_materials_followup_id', 'followup_materials', ['followup_id'])
    op.execute('INSERT INTO followup_materials SELECT id, followup_id FROM recordings WHERE followup_id IS NOT NULL')
    op.execute('UPDATE outbox_messages SET inspection_id=recording_id WHERE recording_id IS NOT NULL')
    op.drop_column('outbox_messages', 'recording_id')
    op.drop_table('recordings')

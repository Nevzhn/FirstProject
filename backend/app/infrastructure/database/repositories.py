from dataclasses import fields

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.domain.inspection import Inspection
from app.domain.recording import Recording
from app.infrastructure.database.models import Recording as RecordingRow
from app.infrastructure.database.models import Inspection as InspectionRow, Checklist as ChecklistRow, Followup, TaskAnswer


def to_domain(row: InspectionRow) -> Inspection:
    return Inspection(**{field.name: getattr(row, field.name) for field in fields(Inspection)})


class SqlAlchemyInspectionRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, inspection_id: str) -> Inspection | None:
        row = self.session.get(InspectionRow, inspection_id)
        return to_domain(row) if row is not None else None

    def list(self, limit: int, offset: int) -> list[Inspection]:
        row = InspectionRow
        query = select(row.id, row.file_key, row.original_filename, row.status, row.created_at,
                       row.duration_seconds, row.processing_stage, row.processed_frames, row.total_frames)
        rows = self.session.execute(query.order_by(row.created_at.desc(), row.id).offset(offset).limit(limit))
        return [Inspection(**values) for values in rows.mappings()]

    def progress(self, inspection):
        self.session.execute(update(InspectionRow).where(InspectionRow.id == inspection.id).values(
            processing_stage=inspection.processing_stage, processed_frames=inspection.processed_frames,
            total_frames=inspection.total_frames))

    def save(self, inspection: Inspection) -> None:
        row = InspectionRow(**{field.name: getattr(inspection, field.name) for field in fields(Inspection)})
        self.session.merge(row)
        self.session.flush()

        original = Recording(inspection.id, inspection.id, None, inspection.file_key,
                             inspection.original_filename, inspection.created_at, inspection.status,
                             inspection.attempts, inspection.duration_seconds, inspection.media_metadata, inspection.error)
        RecordingRepository(self.session).save(original)

    def workflow_data(self, ids):
        # Batch across a page of inspections, without joining two one-to-many tables.
        data = dict(self.session.execute(select(ChecklistRow.inspection_id, ChecklistRow.data)
                                        .where(ChecklistRow.inspection_id.in_(ids))).all())
        records = {key: (data.get(key), [], []) for key in ids}
        for slot, model in enumerate((Followup, TaskAnswer), 1):
            for key, state in self.session.execute(select(model.inspection_id, model.state)
                                                   .where(model.inspection_id.in_(ids))):
                records[key][slot].append(state)
        return records

    def checklist_text(self, inspection_id: str) -> str | None:
        return self.session.scalar(select(ChecklistRow.text).where(ChecklistRow.inspection_id == inspection_id))

    def checklist_data(self, inspection_id: str) -> dict | None:
        return self.session.scalar(select(ChecklistRow.data).where(ChecklistRow.inspection_id == inspection_id))

    def save_checklist(self, inspection_id: str, text: str, data: dict | None = None) -> None:
        self.session.add(ChecklistRow(inspection_id=inspection_id, text=text, data=data))


class RecordingRepository:
    def __init__(self, session):
        self.session = session

    @staticmethod
    def domain(row):
        return Recording(**{f.name: getattr(row, f.name) for f in fields(Recording)})

    def get(self, recording_id):
        row = self.session.get(RecordingRow, recording_id)
        return self.domain(row) if row else None

    def list(self, inspection_id):
        query = select(RecordingRow).where(RecordingRow.inspection_id == inspection_id)
        return [self.domain(row) for row in self.session.scalars(query.order_by(RecordingRow.created_at, RecordingRow.id))]

    def save(self, recording):
        self.session.merge(RecordingRow(**vars(recording)))
        self.session.flush()

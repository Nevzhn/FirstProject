from datetime import datetime, timezone
from typing import BinaryIO
from uuid import uuid4

from app.application.ports import RecordingStorage, UnitOfWorkFactory
from app.domain.workflow import review_policy, workflow_status
from app.domain.checklist_view import checklist_summary, add_followups_to_summary, group_checklist, checklist_text
from app.domain.checklist import validate_profile
from app.domain.errors import UnknownInspection, ChecklistNotReady
from app.domain.inspection import Inspection, Checklist


class CreateInspection:
    def __init__(self, uow: UnitOfWorkFactory, storage: RecordingStorage):
        self.uow = uow
        self.storage = storage

    def __call__(self, source: BinaryIO, original_filename: str | None, max_upload_bytes: int,
                 performed_at: datetime | None = None, duration_seconds: float | None = None, documentation_profile: str | None = None) -> Inspection:
        validate_profile(documentation_profile)
        inspection_id = str(uuid4())
        # Storage cleans partial writes itself; a failed exclusive open must not delete existing files.
        self.storage.save(inspection_id, source, max_upload_bytes)
        try:
            filename = (original_filename or 'recording').replace('\\', '/').rsplit('/', 1)[-1][:255]
            inspection = Inspection(id=inspection_id, file_key=inspection_id, original_filename=filename,
                                    performed_at=performed_at.astimezone(timezone.utc) if performed_at else None,
                                    duration_seconds=duration_seconds, documentation_profile=documentation_profile)
            with self.uow() as uow:
                uow.inspections.save(inspection)
                uow.enqueue(inspection_id)
                uow.commit()
            return inspection
        except Exception:
            self.storage.delete(inspection_id)
            raise


class InspectionQueries:
    def __init__(self, uow: UnitOfWorkFactory):
        self.uow = uow

    def get(self, inspection_id: str) -> Inspection:
        with self.uow() as uow:
            inspection = uow.inspections.get(inspection_id)
            if inspection is None:
                raise UnknownInspection('Испытание не найдено')
            return inspection

    def list(self, limit: int, offset: int) -> list[Inspection]:
        with self.uow() as uow:
            return uow.inspections.list(limit, offset)

    def checklist(self, inspection_id: str) -> Checklist:
        with self.uow() as uow:
            inspection = uow.inspections.get(inspection_id)
            if inspection is None:
                raise UnknownInspection('Испытание не найдено')
            text = uow.inspections.checklist_text(inspection_id)
            if text is None:
                raise ChecklistNotReady(inspection.status)
            data = group_checklist(uow.inspections.checklist_data(inspection_id))
            return Checklist(inspection, checklist_text(data) if data else text, data)

    def recordings(self, inspection_id):
        with self.uow() as uow:
            if uow.inspections.get(inspection_id) is None:
                raise UnknownInspection('Испытание не найдено')
            questions = {s['id']: s['task_key'] for s in uow.followups.list(inspection_id)}
            return [{**vars(r), 'kind': r.kind, 'question_id': questions.get(r.followup_id)}
                    for r in uow.recordings.list(inspection_id)]

    def recording(self, inspection_id, recording_id):
        with self.uow() as uow:
            recording = uow.recordings.get(recording_id)
            if not recording or recording.inspection_id != inspection_id:
                raise UnknownInspection('Запись не найдена в этом испытании')
            question = uow.followups.get(recording.followup_id) if recording.followup_id else None
            return {**vars(recording), 'kind': recording.kind,
                    'question_id': question['task_key'] if question else None}

    def public_views(self, inspections):
        completed = [i.id for i in inspections if i.status == 'completed']
        with self.uow() as uow:
            records = uow.inspections.workflow_data(completed) if completed else {}
        views = []
        for inspection in inspections:
            view = {**vars(inspection), 'workflow_status': 'failed' if inspection.status == 'failed' else 'processing',
                    'progress': None, 'requires_your_response': False}
            if inspection.id in records:
                data, states, answers = records[inspection.id]
                base = checklist_summary(inspection.id, data, '', answers)
                summary = add_followups_to_summary(base, [review_policy(s) for s in states], answers)
                progress = summary['progress']
                view.update(workflow_status=workflow_status(summary),
                            progress={**progress, 'remaining': progress['unresolved']},
                            requires_your_response=summary['requires_your_response'])
            views.append(view)
        return views

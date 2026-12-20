"""Additional material has its own lifecycle, independent of initial analysis."""
from datetime import datetime, timezone
from uuid import uuid4

from app.application.followups import FollowupError, now
from app.application.processing import MAX_ATTEMPTS
from app.domain.errors import InvalidRecording, UnknownInspection
from app.domain.inspection import InspectionStatus
from app.domain.recording import Recording
from app.domain.workflow import review_policy


class SubmitRecording:
    def __init__(self, uow, storage):
        self.uow = uow
        self.storage = storage

    def __call__(self, *, source, original_filename, max_upload_bytes, followup_id, parent_inspection_id):
        key = str(uuid4())
        name = (original_filename or 'recording').replace('\\', '/').rsplit('/', 1)[-1][:255]
        recording = Recording(key, parent_inspection_id, followup_id, key, name, datetime.now(timezone.utc))
        self.storage.save(key, source, max_upload_bytes)
        try:
            with self.uow(followup_id) as uow:
                state = uow.followups.get(followup_id)
                if state is None or state['inspection_id'] != parent_inspection_id:
                    raise FollowupError('Уточнение не найдено в этом испытании')
                state = review_policy(state)
                if state['status'] not in ('waiting_material', 'failed'):
                    raise FollowupError('Сейчас загрузка материала недоступна')
                if state['status'] == 'failed':
                    state['history'] = [*state['history'], {'material_id': state['latest_material_id'],
                                                           'failed': True, 'at': now()}]
                state.update(status='processing', latest_material_id=key, attempts=0, error=None, updated_at=now())
                uow.recordings.save(recording)
                uow.followups.save(state)
                uow.enqueue(parent_inspection_id, recording_id=key)
                uow.commit()
            return recording
        except Exception:
            self.storage.delete(key)
            raise


class ProcessRecording:
    def __init__(self, uow, prepare, followups):
        self.uow = uow
        self.prepare = prepare
        self.followups = followups

    def __call__(self, recording_id):
        with self.uow(recording_id) as uow:
            recording = uow.recordings.get(recording_id)
            if not recording or not recording.followup_id:
                raise UnknownInspection('Дополнительная запись не найдена')
            state = uow.followups.get(recording.followup_id)
            if state['latest_material_id'] != recording_id or state['status'] != 'processing':
                return
            if recording.status not in (InspectionStatus.COMPLETED, InspectionStatus.FAILED):
                self._prepare(uow, recording)
        # Redelivery after a crash between commits resumes review without decoding again.
        self.followups.review_material(recording_id)

    def _prepare(self, uow, recording):
        if recording.attempts >= MAX_ATTEMPTS:
            recording.status = InspectionStatus.FAILED
            recording.error = 'Исчерпан лимит попыток подготовки записи'
        else:
            recording.attempts += 1
            recording.status = InspectionStatus.PROCESSING
            uow.recordings.save(recording)
            uow.commit()
            try:
                result = self.prepare(recording.file_key)
                recording.duration_seconds = result.duration_seconds
                recording.media_metadata = result.metadata
                recording.status = InspectionStatus.COMPLETED
                recording.error = None
            except Exception as exc:
                recording.error = str(exc)[:2000]
                terminal = isinstance(exc, InvalidRecording) or recording.attempts >= MAX_ATTEMPTS
                recording.status = InspectionStatus.FAILED if terminal else InspectionStatus.PENDING
        uow.recordings.save(recording)
        if recording.status != InspectionStatus.COMPLETED:
            uow.enqueue(recording.inspection_id, recording_id=recording.id,
                        failed=recording.status == InspectionStatus.FAILED)
        uow.commit()

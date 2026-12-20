from datetime import datetime, timezone
from uuid import uuid4

from app.domain.workflow import review_policy
from app.domain.task_answers import response_kind, task_key, video_target, material_request
from app.domain.checklist_view import group_checklist
from app.domain.inspection import InspectionStatus


class FollowupError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


class Followups:
    def __init__(self, uow, graph=None):
        self.uow = uow
        self.graph = graph

    def create(self, inspection_id, task_number):
        with self.uow(inspection_id) as uow:
            inspection = uow.inspections.get(inspection_id)
            if inspection is None:
                raise FollowupError('Испытание не найдено')
            if inspection.status != InspectionStatus.COMPLETED:
                raise FollowupError('Сначала дождитесь завершения обработки')
            data = group_checklist(uow.inspections.checklist_data(inspection_id)) or {}
            items = data.get('items', [])
            if not 1 <= task_number <= len(items):
                raise FollowupError('Такого номера задания нет')
            item = items[task_number - 1]
            key = task_key(item)
            answer = next((a for a in uow.task_answers.list(inspection_id) if a['task_key'] == key), None)
            if response_kind(item, answer) != 'video':
                raise FollowupError('Это задание не требует видео')
            for previous in uow.followups.list(inspection_id):
                if previous['task_key'] == key:
                    return previous
            state = {'id': str(uuid4()), 'inspection_id': inspection_id, 'task_key': key,
                     'task_number': task_number, 'task': item, 'status': 'waiting_material',
                     'question': material_request(item),
                     'latest_material_id': None, 'attempts': 0, 'history': [], 'error': None,
                     'created_at': now(), 'updated_at': now()}
            uow.followups.save(state)
            uow.commit()
            return state

    def ensure_for_inspection(self, inspection_id):
        """Idempotent worker step, including recovery after a recording was committed."""
        with self.uow() as uow:
            inspection = uow.inspections.get(inspection_id)
            if (inspection is None or inspection.status != InspectionStatus.COMPLETED):
                return []
            data = group_checklist(uow.inspections.checklist_data(inspection_id)) or {}
            numbers = [n for n, item in enumerate(data.get('items', []), 1)
                       if response_kind(item) == 'video']
        return [self.create(inspection_id, n) for n in numbers]

    def get(self, inspection_id, followup_id):
        with self.uow() as uow:
            state = uow.followups.get(followup_id)
            if state is None or state['inspection_id'] != inspection_id:
                raise FollowupError('Уточнение не найдено в этом испытании')
            return state

    def list(self, inspection_id):
        with self.uow() as uow:
            if uow.inspections.get(inspection_id) is None:
                raise FollowupError('Испытание не найдено')
            return [review_policy(s) for s in uow.followups.list(inspection_id)]

    def review_material(self, material_id):
        with self.uow() as uow:
            recording = uow.recordings.get(material_id)
            followup_id = recording.followup_id if recording else None
        if followup_id is None:
            return
        with self.uow(followup_id) as uow:
            state = uow.followups.get(followup_id)
            if state['latest_material_id'] != material_id or state['status'] != 'processing':
                return  # Duplicate/stale RabbitMQ deliveries cannot rewind a conversation.
            material = uow.recordings.get(material_id)
            if material.status not in (InspectionStatus.COMPLETED, InspectionStatus.FAILED):
                return  # Existing recording retry/outbox handles the unfinished analysis.
            if state['attempts'] >= 3:
                state.update(status='failed', error='Исчерпан лимит запусков после прерывания обработки', updated_at=now())
                uow.followups.save(state)
                uow.commit()
                return
            state['attempts'] += 1
            uow.followups.save(state)
            uow.commit()
            try:
                if material.status == InspectionStatus.FAILED:
                    raise FollowupError('Дополнительная запись не обработана: ' + (material.error or 'ошибка'))
                result = self.graph.invoke({'target': video_target(state['task']),
                                            'task': material_request(state['task']),
                                            'frames': (material.media_metadata or {}).get('frames', [])})
                state.update(status=result['status'], question=result['question'], error=None)
                state['history'] = [*state['history'], {'material_id': material_id, 'at': now(),
                                    'graph': result}]
                state = review_policy(state)
            except Exception as exc:
                state['error'] = str(exc)[:1000]
                if state['attempts'] >= 3 or material.status == InspectionStatus.FAILED:
                    state['status'] = 'failed'
                    state['question'] = 'Не удалось проверить дополнительную запись. Можно загрузить новую.'
                else:
                    uow.enqueue(state['inspection_id'], recording_id=material_id)
            state['updated_at'] = now()
            uow.followups.save(state)
            uow.commit()

    def confirm(self, inspection_id, followup_id, accepted, comment):
        with self.uow(followup_id) as uow:
            state = uow.followups.get(followup_id)
            if state is None or state['inspection_id'] != inspection_id:
                raise FollowupError('Уточнение не найдено в этом испытании')
            state = review_policy(state)
            if state['status'] != 'needs_review':
                raise FollowupError('Подтверждение возможно только после запроса ручной проверки')
            state['status'] = 'closed' if accepted else 'waiting_material'
            state['question'] = ('Материалы подтверждены человеком. Исправность изделия этим не установлена.' if accepted else
                                 material_request(state['task']))
            state['history'] = [*state['history'], {'human_review': accepted, 'comment': comment, 'at': now()}]
            state['updated_at'] = now()
            uow.followups.save(state)
            uow.commit()
            return state

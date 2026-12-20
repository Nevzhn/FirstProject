from app.application.followups import FollowupError, now
from app.domain.checklist_view import group_checklist
from app.domain.task_answers import answer_kind, choices, task_key
from app.domain.inspection import InspectionStatus


class TaskAnswers:
    def __init__(self, uow):
        self.uow = uow

    def list(self, inspection_id):
        with self.uow() as uow:
            return uow.task_answers.list(inspection_id)

    def answer(self, inspection_id, number, answer, comment, related_task_numbers=None):
        related = sorted(set(related_task_numbers or []))
        with self.uow(inspection_id) as uow:
            inspection = uow.inspections.get(inspection_id)
            if inspection is None or inspection.status != InspectionStatus.COMPLETED:
                raise FollowupError('Нужно существующее обработанное испытание')
            items = (group_checklist(uow.inspections.checklist_data(inspection_id)) or {}).get('items', [])
            if not 1 <= number <= len(items):
                raise FollowupError('Такого номера задания нет')
            kind = answer_kind(items[number - 1])
            if kind is None or answer not in choices(kind):
                raise FollowupError('Этот ответ не подходит заданию')
            if related and answer != 'example':
                raise FollowupError('Связанные задания можно снять только при явном ответе example')
            for target in related:
                if not 1 <= target <= len(items) or answer_kind(items[target - 1]) != 'listening' or target == number:
                    raise FollowupError('Связанный номер должен указывать на отдельную проверку звука')
            previous = {state['task_key']: state for state in uow.task_answers.list(inspection_id)}
            current = previous.get(task_key(items[number - 1]))
            if current and current['answer'] != 'uncertain':
                raise FollowupError('На этот вопрос уже ответили')
            saved = []
            for target in [number, *related]:
                key = task_key(items[target - 1])
                payload = {'answer': answer, 'comment': comment, 'origin_task_key': task_key(items[number - 1])}
                state = previous.get(key)
                if state is None or any(state.get(k) != v for k, v in payload.items()):
                    event = {**payload, 'at': now(), 'explicit_related_tasks': related}
                    state = {'inspection_id': inspection_id, 'task_key': key, 'task_number': target,
                             **event, 'history': [*((state or {}).get('history') or []), event]}
                    uow.task_answers.save(state)
                saved.append(state)
            uow.commit()
            return {'message': 'Ответ сохранён. Обновите краткий результат.', 'answers': saved,
                    'summary_url': f'/inspections/{inspection_id}/checklist/summary'}

"""One external question/answer contract over the existing internal workflows."""
from app.domain.inspection_report import frame_checks, inspection_report
from app.domain.workflow import workflow_status, video_attempt, decision_reason
from app.domain.task_answers import text_question
from app.application.followups import FollowupError
from app.domain.checklist_view import checklist_summary, add_followups_to_summary


LABELS = {'yes': 'Да', 'no': 'Нет', 'accepted': 'Материалов достаточно', 'rejected': 'Материалов недостаточно',
          'example': 'Читал пример', 'real_event': 'Описывал реальное событие',
          'heard': 'Щелчок слышен', 'not_heard': 'Щелчок не слышен', 'uncertain': 'Не могу определить'}


class Questions:
    def __init__(self, queries, followups, answers, submit_recording):
        self.queries, self.followups, self.answers, self.submit_recording = queries, followups, answers, submit_recording

    def summary(self, inspection_id):
        checklist = self.queries.checklist(inspection_id)
        states = self.followups.list(inspection_id)
        answers = self.answers.list(inspection_id)
        base = checklist_summary(inspection_id, checklist.data, checklist.text, answers)
        summary = add_followups_to_summary(base, states, answers)
        state_by_key = {state['task_key']: state for state in states}
        requests = []
        for task in summary['tasks']:
            if not task['response_supported']:
                continue
            key = task['task_key']
            state = state_by_key.get(key)
            if state:
                status = state['status']
                expected = ('video' if status in ('waiting_material', 'failed') else
                            'confirmation' if status == 'needs_review' else None)
                question = ('Дополнительная запись обрабатывается. Дождитесь результата.' if status == 'processing' else state['question'])
                choices = [{'value': 'accepted', 'label': 'Материалов достаточно'},
                           {'value': 'rejected', 'label': 'Нужен другой ракурс'}] if expected == 'confirmation' else []
            elif task.get('response_kind') == 'video':
                status, expected, question, choices = 'waiting_material', 'video', task['action'], []
            else:
                status = 'answered' if task['resolved'] else 'waiting_text'
                expected = None if task['resolved'] else ('confirmation' if task['answer_kind'] == 'confirmation' else 'text_choice')
                question = task['status'] if task['resolved'] else text_question(task['answer_kind'], task['action'])
                choices = [{'value': value, 'label': LABELS[value]} for value in task['answer_choices']] if expected else []
            url = f'/inspections/{inspection_id}/questions/{key}/answers'
            if state and status == 'needs_review' and 'вручную' not in question:
                question = 'Просмотрите видеоответ целиком. Достаточно ли материалов для проверки?'
            request = {'frame_checks': frame_checks(state), 'attempt': video_attempt(state) if state else 0,
                       'reason': decision_reason(state) if state else None,
                       'id': key, 'task_number': task['number'], 'status': status, 'question': question,
                       'requires_your_response': task['requires_your_response'], 'expected_response': expected,
                       'choices': choices, 'answer_url': url if task['requires_your_response'] else None,
                       'latest_material_id': state['latest_material_id'] if state else None}
            task['question_id'] = key
            task['answer_url'] = request['answer_url']
            requests.append(request)
        actionable = [item for item in requests if item['requires_your_response']]
        summary.pop('followups', None)
        summary.pop('requests', None)
        summary.update(workflow_status=workflow_status(summary), questions=requests, next_action=actionable[0] if actionable else None,
                       requires_your_response=bool(actionable))
        summary['report'] = inspection_report(checklist.inspection, summary)
        return summary

    def answer(self, inspection_id, question_id, choice, comment, file, max_upload_bytes):
        summary = self.summary(inspection_id)
        question = next((q for q in summary['questions'] if q['id'] == question_id), None)
        if question is None:
            raise FollowupError('Вопрос не найден в этом испытании')
        if not question['requires_your_response']:
            raise FollowupError('Сейчас вопрос не ожидает ответа')
        expected = question['expected_response']
        material_id = None
        if expected == 'video':
            if file is None or choice is not None or comment:
                raise FollowupError('На этот вопрос нужно ответить только файлом в поле file')
            state = self.followups.create(inspection_id, question['task_number'])
            material = self.submit_recording(source=file.file, original_filename=file.filename,
                max_upload_bytes=max_upload_bytes, followup_id=state['id'], parent_inspection_id=inspection_id)
            material_id = material.id
        else:
            if file is not None:
                raise FollowupError('Этот вопрос ожидает текстовый ответ, файл не нужен')
            if choice not in {option['value'] for option in question['choices']} or not comment.strip():
                raise FollowupError('Выберите choice из choices и заполните comment')
            state = next((s for s in self.followups.list(inspection_id) if s['task_key'] == question_id), None)
            if expected == 'confirmation' and state:
                self.followups.confirm(inspection_id, state['id'], choice == 'accepted', comment)
            else:
                self.answers.answer(inspection_id, question['task_number'], choice, comment)
        updated = self.summary(inspection_id)
        return {'message': 'Ответ принят. Дополнительная запись обрабатывается.' if material_id else 'Ответ сохранён.',
                'workflow_status': updated['workflow_status'], 'material_id': material_id,
                'recording_url': f'/inspections/{inspection_id}/recordings/{material_id}' if material_id else None,
                'summary_url': f'/inspections/{inspection_id}/checklist/summary',
                'questions_url': f'/inspections/{inspection_id}/questions',
                'requires_your_response': updated['requires_your_response'], 'next_action': updated['next_action']}

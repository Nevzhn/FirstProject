"""Readable checklist views; preserve every original observation when grouping."""
from copy import deepcopy
from app.domain.task_answers import choices, response_kind, task_key, text_question, material_request


def group_checklist(data: dict | None) -> dict | None:
    if data is None or 'items' not in data:
        return data
    result = deepcopy(data)
    groups = {}
    for item in result['items']:
        source = item['source']
        key = (item.get('response_kind'), item['action'], item['status'], source['document_id'], source['document_version'],
               source['model_id'], source['section_id'], item.get('proposal_origin', 'llm'),
               item.get('generator_model'), item.get('requirement_quote'))
        details = item.get('details') or [{k: item.get(k) for k in (
            'observation', 'reason', 'generator_model', 'proposal_origin', 'requirement_quote')}]
        if key in groups:
            groups[key]['details'].extend(details)
        else:
            groups[key] = {**item, 'details': details}
    result['items'] = list(groups.values())
    return result


def checklist_text(data: dict) -> str:
    if data.get('mode') == 'missing_profile':
        return 'Запись обработана. Для списка проверок выберите профиль документации.'
    items = data.get('items', [])
    lines = [f'Запись обработана. Заданий для проверки: {len(items)}. Это учебный список дополнительных проверок.']
    for n, item in enumerate(items, 1):
        lines.append(f"{n}. {item['action']} Причина: {item['reason']} Основание: {item['source']['section_id']}.")
    if data.get('observations_truncated'):
        lines.append('Список неполный: обработаны только первые 8 наблюдений.')
    return '\n'.join(lines)


def checklist_summary(inspection_id: str, data: dict | None, text: str, answers=None) -> dict:
    by_key = {record['task_key']: record for record in answers or []}
    data = group_checklist(data)
    tasks = []
    for n, item in enumerate((data or {}).get('items', []), 1):
        details = item['details']
        ranges = []
        for detail in details:
            observation = detail.get('observation') or {}
            start, end = observation.get('start_seconds'), observation.get('end_seconds')
            if start is not None and end is not None and {'start_seconds': start, 'end_seconds': end} not in ranges:
                ranges.append({'start_seconds': start, 'end_seconds': end})
        source = item['source']
        key = task_key(item)
        kind = response_kind(item, by_key.get(key))
        tasks.append({'task_key': key, 'response_kind': kind, 'answer_kind': None if kind == 'video' else kind,
                      'number': n, 'action': material_request(item) if kind == 'video' else item['action'],
                      'reason': item['reason'],
                      'status': item['status'], 'time_ranges': ranges, 'observation_count': len(details),
                      'source': f"{source['document_id']} / {source['section_id']} (версия {source['document_version']})"})
    return {'inspection_id': inspection_id, 'message': checklist_text(data) if data else text,
            'status_explanation': 'Обработка завершена. Это не означает, что испытание пройдено.',
            'tasks': tasks, 'incomplete': bool((data or {}).get('observations_truncated')),
            'details_url': f'/inspections/{inspection_id}/checklist'}


def followup_view(state: dict) -> dict:
    status = state['status']
    needs_video = status in ('waiting_material', 'failed')
    needs_review = status == 'needs_review'
    question = state['question']
    if status == 'processing':
        question = 'Дополнительная запись обрабатывается. Дождитесь результата.'
    return {k: state[k] for k in ('id', 'task_number', 'status', 'latest_material_id')} | {
        'followup_id': state['id'], 'inspection_id': state['inspection_id'],
        'requires_your_response': needs_video or needs_review,
        'question': question,
        'expected_response': 'video' if needs_video else 'human_confirmation' if needs_review else None,

    }


def add_followups_to_summary(summary: dict, states: list[dict], answers: list[dict] | None = None) -> dict:
    followups = [followup_view(state) for state in states]
    text_requests = []
    answers_by_key = {answer['task_key']: answer for answer in answers or []}
    by_key = {state['task_key']: state for state in states}
    tasks = []
    labels = {'waiting_material': 'Ожидается дополнительная запись',
              'processing': 'Дополнительная запись обрабатывается',
              'needs_review': 'Ожидается подтверждение человеком',
              'failed': 'Не удалось обработать запись; можно загрузить новую'}
    for original in summary['tasks']:
        task = deepcopy(original)
        state = by_key.get(task.get('task_key'))
        task['initial_status'] = original['status']
        task.update(resolved=False, response_supported=state is not None,
                    requires_your_response=False, resolution='unresolved', confirmation=None,
                    followup_id=state['id'] if state else None)
        if state:
            reviews = [entry for entry in state['history'] if 'human_review' in entry]
            confirmed = state['status'] == 'closed' and bool(reviews) and reviews[-1]['human_review'] is True
            task['requires_your_response'] = state['status'] in ('waiting_material', 'needs_review', 'failed')
            if confirmed:
                task.update(resolved=True, resolution='materials_confirmed', status='Материалы подтверждены человеком',
                            confirmation={'comment': reviews[-1]['comment'], 'at': reviews[-1]['at'],
                                          'material_id': state['latest_material_id']})
            else:
                task['resolution'] = state['status'] if state['status'] in labels else 'unresolved'
                task['status'] = labels.get(state['status'], 'Не решено: подтверждение не найдено')
        else:
            task['status'] = 'Не решено: ответ для этого задания пока не поддерживается'
        kind = task.get('answer_kind')
        task.update(answer_url=None, answer_choices=[], text_answer=None)
        if not state and task.get('response_kind') == 'video':
            task.update(response_supported=True, requires_your_response=True,
                        status=labels['waiting_material'], resolution='waiting_material')
            text_requests.append({'task_number': task['number'], 'requires_your_response': True,
                                  'question': task['action'], 'expected_response': 'video'})
        if kind and not state:
            answer_url = f"/inspections/{summary['inspection_id']}/questions/{task['task_key']}/answers"
            task.update(response_supported=True, requires_your_response=True, answer_url=answer_url,
                        answer_choices=choices(kind), status='Ожидается текстовый ответ')
            record = answers_by_key.get(task['task_key'])
            if record:
                value = record['answer']
                answer_labels = {'yes': 'Ответ пользователя: да', 'no': 'Ответ пользователя: нет',
                          'accepted': 'Достаточность материалов подтверждена человеком',
                          'rejected': 'Материалов недостаточно, вопрос остаётся открытым',
                          'example': 'Подтверждено пользователем: читал пример; проверка не требуется',
                          'real_event': 'Пользователь подтвердил: описывал реальное событие',
                          'heard': 'По ответу пользователя: щелчок слышен',
                          'not_heard': 'По ответу пользователя: щелчок не слышен',
                          'uncertain': 'Пользователь затрудняется ответить; вопрос остаётся открытым'}
                pending = value in ('uncertain', 'rejected')
                task.update(resolved=not pending, requires_your_response=pending,
                            resolution='not_applicable' if value == 'example' else 'human_answer' if not pending else 'unresolved',
                            status=answer_labels[value], text_answer={k: record[k] for k in ('answer', 'comment', 'at')})
            if task['requires_your_response']:
                text_requests.append({'inspection_id': summary['inspection_id'], 'task_number': task['number'],
                    'status': 'waiting_text', 'requires_your_response': True,
                    'question': text_question(kind, task['action']),
                    'expected_response': 'text_choice', 'answer_url': answer_url,
                    'answer_choices': choices(kind), 'answer_example': {'answer': choices(kind)[0], 'comment': 'Просто читал пример'}})
        tasks.append(task)
    requests = sorted(followups + text_requests, key=lambda item: item['task_number'])
    actionable = [item for item in requests if item['requires_your_response']]
    total = len(tasks)
    resolved = sum(task['resolved'] for task in tasks)
    unsupported = sum(not task['response_supported'] for task in tasks)
    progress = {'total': total, 'resolved': resolved, 'unresolved': total - resolved,
                'awaiting_user': sum(task['requires_your_response'] for task in tasks),
                'processing': sum(task['resolution'] == 'processing' for task in tasks),
                'unsupported': unsupported}
    message = f'Решено заданий: {resolved} из {total}. Осталось: {total - resolved}.' if total else summary['message']
    if actionable:
        message += f" Нужен ваш ответ: {actionable[0]['question']}"
    elif progress['processing']:
        message += ' Дополнительная запись обрабатывается. Обновите этот результат позже.'
    if unsupported:
        message += f' Для {unsupported} заданий ответ через API пока не поддерживается.'
    if summary['incomplete']:
        message += ' Список наблюдений обрезан; результат неполный.'
    return {**summary, 'message': message, 'tasks': tasks, 'progress': progress,
            'all_tasks_resolved': bool(total) and resolved == total and not summary['incomplete'],
            'observations_truncated': summary['incomplete'],
            'incomplete_explanation': 'Поле incomplete означает обрезку списка наблюдений, а не наличие нерешённых заданий.',
            'requires_your_response': bool(actionable),
            'next_action': actionable[0] if actionable else None, 'followups': followups, 'requests': requests}

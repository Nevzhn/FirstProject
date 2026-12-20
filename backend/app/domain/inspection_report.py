"""Read-only report from speech, visual estimates and current checklist state."""
import re


def frame_checks(state):
    if not state or state['status'] in ('processing', 'failed'):
        return []
    latest = state.get('latest_material_id')
    for entry in reversed(state['history']):
        if 'graph' in entry and entry.get('material_id') == latest:
            return [{'seconds': f['requested_timestamp_seconds'], 'status': f['status']}
                    for f in entry['graph'].get('assessments', [])]
    return []


def motion_claim(event):
    text = event['statement'].casefold()
    if event.get('statement_kind') == 'conditional' or re.search(r'\b(если|ли)\b|\?', text):
        return None
    if re.search(r'\b(люфт\s+(не обнаружен|отсутствует|не выявлен)|нет люфта|люфта нет)\b', text):
        return 'denied'
    if re.search(r'\b(имеет|есть|обнаружен|вижу|наблюдается)\s+люфт\b|\bлюфт (есть|обнаружен)\b', text):
        return 'reported'
    return None


def inspection_report(inspection, summary):
    events = inspection.event_observations or []
    motion = [e for e in events if e.get('event_kind') == 'motion' or e['keyword'].startswith('люфт')]
    claims = {motion_claim(e) for e in motion}
    conflict = {'reported', 'denied'} <= claims
    statements = {}
    # Preserve both sides of conflicting reports even on a long recording.
    priority = []
    if conflict:
        priority = [next(e for e in motion if motion_claim(e) == kind) for kind in ('denied', 'reported')]
    for event in priority + events:
        start = event.get('statement_start_seconds', event['start_seconds'])
        statements[start, event['statement']] = None
        if len(statements) == 4:
            break
    highlights = [{'seconds': t, 'text': text} for t, text in sorted(statements)]
    if not highlights:
        for seg in (inspection.transcription or {}).get('segments', [])[:2]:
            highlights.append({'seconds': seg['start_seconds'], 'text': seg['text']})
    findings = []
    if conflict:
        text = 'В одной реплике люфт отрицают, в другой сообщают о нём.'
        if not summary.get('all_tasks_resolved'):
            text += ' Уточните, об одном ли соединении идёт речь.'
        findings.append(text)
    if motion:
        findings.append('По отдельным кадрам нельзя установить наличие или отсутствие люфта.')
    if any(e.get('event_kind') == 'audio' for e in events):
        findings.append('В речи упоминается звук. Его наличие по кадрам не оценивалось.')
    if not findings and events:
        visible = sum(e.get('status') == 'visible' for e in events)
        findings.append(f'Модель отметила видимость цели в {visible} из {len(events)} эпизодов.')
    if not findings and not events:
        findings.append('По ключевым словам не выделено эпизодов.')
    reviewed = [t for t in summary.get('tasks', []) if t.get('resolution') == 'materials_confirmed']
    if len(reviewed) == 1:
        findings.append(f"Человек подтвердил достаточность материалов для задания №{reviewed[0]['number']}.")
    elif reviewed:
        numbers = ', '.join(str(t['number']) for t in reviewed)
        findings.append(f'Человек подтвердил достаточность материалов для заданий № {numbers}.')
    for task in summary.get('tasks', []):
        if task.get('text_answer') and task.get('resolved'):
            findings.append(f"Задание №{task['number']}. {task['status']}.")
    videos = [q for q in summary.get('questions', []) if q.get('frame_checks')]
    if videos:
        q = next((q for q in videos if q['requires_your_response']), videos[0])
        checks = q['frame_checks']
        visible = {f['seconds'] for f in checks if f['status'] == 'visible'}
        findings.append(f"Задание №{q['task_number']}, видеоответ №{q['attempt']}. "
                        f"Модель отметила цель в {len(visible)} из {len(checks)} проверенных кадров.")
    progress = summary['progress']
    if not progress['total']:
        outcome = summary['message']
    elif summary['all_tasks_resolved']:
        outcome = f"Все задания закрыты ({progress['total']})."
    else:
        outcome = f"Закрыто заданий {progress['resolved']} из {progress['total']}. Осталось {progress['unresolved']}."
    if summary['incomplete']:
        outcome += ' Учтена только часть наблюдений.'
    next_action = summary['next_action']
    next_step = None
    if next_action:
        next_step = {'video': 'Загрузите видеоответ', 'text_choice': 'Ответьте на вопрос',
                     'confirmation': 'Проверьте материалы и подтвердите решение'}[next_action['expected_response']]
        next_step += f" по заданию №{next_action['task_number']}."
    elif progress['processing']:
        next_step = 'Идёт анализ видеоответа. Результат обновится автоматически.'
    elif progress['unsupported']:
        next_step = 'Остались задания без формы ответа. Проверьте их вручную.'
    return {'outcome': outcome, 'findings': findings, 'highlights': highlights, 'next_step': next_step}

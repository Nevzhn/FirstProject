"""Public progress and review policy derived from persisted task history."""
from typing import Literal

WorkflowStatus = Literal['processing', 'waiting_for_user', 'analyzing_response',
                         'needs_review', 'resolved', 'failed', 'no_checklist']
VIDEO_LIMIT = 3


def workflow_status(summary: dict) -> WorkflowStatus:
    progress = summary['progress']
    if summary['all_tasks_resolved']:
        return 'resolved'
    if any(t['resolution'] == 'failed' for t in summary['tasks']):
        return 'failed'
    if any(t['resolution'] == 'needs_review' or
           (t.get('answer_kind') == 'confirmation' and t['requires_your_response'])
           for t in summary['tasks']):
        return 'needs_review'
    if progress['awaiting_user']:
        return 'waiting_for_user'
    if progress['processing']:
        return 'analyzing_response'
    if summary['incomplete'] or progress['unsupported']:
        return 'needs_review'
    return 'no_checklist'


def video_attempt(state):
    ids = {e.get('material_id') for e in state['history']}
    ids.add(state.get('latest_material_id'))
    return len(ids - {None})


def review_policy(state):
    """Also applied on reads so historical questions can reach manual review."""
    if state['status'] != 'waiting_material':
        return state
    unsuccessful = set()
    for entry in reversed(state['history']):
        if 'human_review' in entry or 'graph' not in entry:
            break
        if entry['graph'].get('status') != 'waiting_material':
            break
        unsuccessful.add(entry['material_id'])
    if not unsuccessful:
        return state
    if len(unsuccessful) < VIDEO_LIMIT:
        graph = state['history'][-1]['graph']
        if not graph.get('assessments'):
            hint = 'Проверьте, что файл содержит видеодорожку.'
        else:
            hint = 'Снимите с другого ракурса и удерживайте объект в кадре несколько секунд.'
        return {**state, 'question': f"{state['task']['action']} {hint}"}
    return {**state, 'status': 'needs_review',
            'question': 'После трёх попыток проверьте записи вручную. Достаточно ли материалов?'}


def decision_reason(state):
    if state['status'] == 'processing':
        return None
    if state['status'] == 'failed':
        return 'Не удалось обработать запись. Проверьте файл и попробуйте снова.'
    if not state['history']:
        return None
    last = state['history'][-1]
    if 'human_review' in last:
        return last.get('comment')
    graph = last.get('graph', {})
    frames = graph.get('assessments', [])
    if not frames:
        return 'В дополнительной записи нет кадров для анализа.'
    visible = {f['requested_timestamp_seconds'] for f in frames if f['status'] == 'visible'}
    count = f'Модель отметила цель в {len(visible)} из {len(frames)} проверенных кадров.'
    if len(visible) < 2:
        return count + ' Для автоматической проверки нужны хотя бы два разных момента.'
    if graph.get('status') == 'needs_review':
        return count + ' Видимость в отдельные моменты не гарантирует непрерывного обзора.'
    return count + ' Для оценки всей записи нужен другой ракурс.'

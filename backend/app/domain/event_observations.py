"""Bind a keyword occurrence to its utterance and aggregate frame assessments."""

import re


def event_kind(keyword: str) -> str:
    word = keyword.casefold().replace('ё', 'е')
    if word.startswith(('щелч', 'стук', 'скрип')):
        return 'audio'
    if word.startswith('люфт'):
        return 'motion'
    return 'visual'


def target_group(keyword: str) -> str:
    if keyword.startswith(('креплен', 'винт')):
        return 'fastener'
    return keyword


def event_context(event: dict, transcription: dict | None, index: int) -> dict:
    segments = (transcription or {}).get('segments', [])
    overlaps = [(max(0, min(s['end_seconds'], event['end_seconds']) - max(s['start_seconds'], event['start_seconds'])), s) for s in segments]
    best = max(overlaps, key=lambda pair: pair[0], default=(0, None))
    segment = best[1] if best[0] > 0 else None
    statement = segment['text'] if segment else event['word']
    # Preserve the enclosing sentence when it contains a condition.
    clauses = [part.strip() for part in re.split(r'[.!?;,]+', statement) if part.strip()]
    target = event['keyword'].casefold().replace('ё', 'е')
    matching = [part for part in clauses if target in part.casefold().replace('ё', 'е')]
    focused = matching[0] if len(matching) == 1 and len(clauses) > 1 else statement
    sentences = [part.strip() for part in re.split(r'[.!?;]+', statement) if part.strip()]
    target_sentences = [part for part in sentences if target in part.casefold().replace('ё', 'е')]
    conditional = False
    if len(target_sentences) == 1 and re.search(r'\bесли\b', target_sentences[0], re.IGNORECASE):
        focused = target_sentences[0]
        conditional = True
    elif re.search(r'\bесли\b', focused, re.IGNORECASE):
        conditional = True
    return {**event, 'event_kind': event_kind(event['keyword']), 'full_statement': statement, 'statement_kind': 'conditional' if conditional else 'unclassified', 'event_id': f'event_{index:04d}',
            'statement': focused,
            'statement_start_seconds': segment['start_seconds'] if segment else event['start_seconds'],
            'statement_end_seconds': segment['end_seconds'] if segment else event['end_seconds']}


def summarize_event(context: dict, assessments: list[dict]) -> dict:
    # Visibility of a target is not verification of the full spoken claim.
    if context['keyword'].startswith(('люфт', 'щелч', 'стук', 'скрип')):
        status = 'uncertain'
        reason = ('Требуется прослушивание соответствующего аудиофрагмента человеком; оценка звука по кадрам не выполнялась.'
                  if event_kind(context['keyword']) == 'audio' else
                  'Отдельные неподвижные кадры не подтверждают движение или люфт.')
    elif any(frame['status'] == 'visible' for frame in assessments):
        status = 'visible'
        reason = 'Модель отметила целевой объект или признак хотя бы на одном выбранном кадре.'
    elif assessments and all(frame['status'] == 'not_visible' for frame in assessments):
        status = 'not_visible'
        reason = 'На выбранных кадрах модель не обнаружила целевой объект или признак; это не доказывает его отсутствие в видео.'
    else:
        status = 'uncertain'
        reason = 'Недостаточно однозначных кадров для проверки видимости цели.'
    return {**context, 'assessment_scope': 'audio_review' if event_kind(context['keyword']) == 'audio' else 'target_visibility', 'status': status,
            'reason': reason, 'frame_assessments': assessments}

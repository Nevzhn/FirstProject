from hashlib import sha256
from typing import Literal

ResponseKind = Literal['video', 'clarification', 'listening', 'verification', 'confirmation']


def task_key(item):
    source = item['source']
    identity = source['document_id'] + source['section_id'] + item['action']
    if item.get('response_kind'):
        identity += '\0' + item['response_kind']
    return sha256(identity.encode()).hexdigest()


def response_kind(item, answer=None):
    if item.get('response_kind') == 'confirmation' and (answer or {}).get('answer') == 'rejected':
        return 'video'
    if item.get('response_kind'):
        return item['response_kind']
    # Read older JSON without rewriting historical task IDs or saved answers.
    source = item['source']
    observations = [d.get('observation') or {} for d in item.get('details', [])] or [item.get('observation') or {}]
    if any(o.get('statement_kind') == 'conditional' for o in observations):
        return 'clarification'
    kinds = {o.get('event_kind') for o in observations}
    if 'audio' in kinds:
        return 'listening'
    if 'motion' in kinds or (source['document_id'] == 'DEMO-REG-001' and source['section_id'] == 'DEMO-04'):
        return 'video'
    return None


def answer_kind(item):
    kind = response_kind(item)
    return None if kind == 'video' else kind


def video_target(item):
    obs = item.get('observation') or {}
    if obs.get('event_kind') == 'motion':
        return 'обе стороны соединения одновременно'
    return obs.get('target') or item['source'].get('title') or 'объект проверки'


def choices(kind):
    return {'clarification': ['example', 'real_event'],
            'listening': ['example', 'heard', 'not_heard', 'uncertain'],
            'verification': ['yes', 'no', 'uncertain'],
            'confirmation': ['accepted', 'rejected']}[kind]


def text_question(kind, action):
    if kind == 'clarification':
        return 'Вы читали пример или описывали реальное событие?'
    if kind == 'listening':
        return 'Это был пример? Если событие реальное, прослушайте фрагмент: слышен ли щелчок?'
    return action


def material_request(item):
    if item.get('response_kind') == 'confirmation':
        return f"Загрузите дополнительную запись для проверки. Исходное задание — {item['action']}"
    return item['action']

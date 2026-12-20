"""Reviewed actions for the explicit fictional DEMO-HINGE-01@1.0 profile.

These are policy rules, not model-generated conclusions. Each requires an exact
passage in a retrieved document; other profiles must define their own rules.
"""
from app.domain.event_observations import target_group


def propose_demo_action(observation: dict, sources: list) -> dict | None:
    target = observation.get('target') or ''
    kind = observation.get('event_kind')
    conditional = observation.get('statement_kind') == 'conditional'
    if kind == 'audio':
        section = 'DEMO-06'
        quote = 'Если тестировщик сообщает о щелчке или скрипе, сохранить время реплики и запросить соответствующий аудиофрагмент для прослушивания человеком.'
        action = 'Прослушайте аудиофрагмент около времени реплики и сообщите, слышен ли щелчок или скрип.'
        reason = 'Есть упоминание звука в речи; автоматическое обнаружение звуков не выполнялось.'
        status = 'требуется проверка'
    elif kind == 'motion':
        section = 'DEMO-05'
        quote = 'В учебном сценарии запросить непрерывный фрагмент, где одновременно видны обе стороны соединения, и результат проверки человеком по применимой реальной инструкции, если она существует.'
        action = 'Покажите непрерывный видеофрагмент, где одновременно видны обе стороны соединения; результат проверки должен подтвердить человек.'
        reason = 'Упоминание люфта и отдельные кадры не подтверждают относительное перемещение деталей.'
        status = 'недостаточно данных'
    elif target_group(target) == 'fastener':
        section = 'DEMO-04'
        quote = 'Если часть крепления перекрыта или вышла за кадр, запросить другой ракурс.'
        # Even a "visible" VLM verdict is not verification of the full connection.
        action = 'Покажите крепление и винты крупным планом с другого ракурса, не перекрывая их рукой.'
        reason = 'По реплике и выбранным оценкам кадров нельзя подтвердить полноту осмотра крепежа.'
        status = 'недостаточно данных'
    else:
        return None
    if conditional:
        action = 'Уточните, описываете ли вы произошедшее событие или условный пример.'
        reason = 'В реплике есть условие «если»; событие не считается заявленным как произошедшее.'
        status = 'недостаточно данных'
    source = next((s for s in sources if s.document_id == 'DEMO-REG-001'
                   and s.model_id == 'DEMO-HINGE-01' and s.document_version == '1.0'
                   and s.section_id == section and quote in s.text), None)
    if source is None:
        raise ValueError(f'В найденных источниках нет проверенного требования {section}; действие не сформировано')
    return {'response_kind': 'clarification' if conditional else 'listening' if kind == 'audio' else 'video',
            'status': status, 'action': action, 'reason': reason, 'source_section_id': section,
            'model': 'demo-policy-v1', 'proposal_origin': 'demo_policy', 'requirement_quote': quote}

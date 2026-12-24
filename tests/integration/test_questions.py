from copy import deepcopy
from sqlalchemy.orm import Session
from app.infrastructure.database.models import Checklist
from tests.integration.test_followups import setup_question


def add_audio_tasks(client, engine, parent):
    with Session(engine) as session:
        row = session.get(Checklist, parent)
        data = deepcopy(row.data)
        for conditional in [True, False]:
            item = deepcopy(data['items'][0])
            item['source']['section_id'] = 'DEMO-06'
            item['action'] = 'Уточните смысл' if conditional else 'Прослушайте звук'
            item['observation'] = {'id': 'conditional' if conditional else 'sound', 'event_kind': 'audio',
                                   'statement_kind': 'conditional' if conditional else 'unclassified'}
            data['items'].append(item)
        row.data = data
        session.commit()


def test_text_choices_use_same_answer_route_and_do_not_cancel_other_reports(client):
    parent, engine, base, _ = setup_question(client)
    add_audio_tasks(client, engine, parent)
    questions = client.get(base).json()
    assert len(questions) == 3
    conditional, sound = questions[1:]
    assert conditional['expected_response'] == 'text_choice'
    assert conditional['choices'][0]['label'] == 'Читал пример'
    response = client.post(conditional['answer_url'], data={'choice': 'example', 'comment': 'Просто читал пример'})
    assert response.status_code == 200, response.text
    summary = client.get(f'/inspections/{parent}/checklist/summary').json()
    assert summary['tasks'][1]['resolved'] is True
    assert summary['tasks'][2]['resolved'] is False
    assert summary['tasks'][0]['resolved'] is False
    assert summary['progress']['resolved'] == 1
    assert client.post(conditional['answer_url'], data={'choice': 'example', 'comment': 'Повтор'}).status_code == 409
    assert client.post(sound['answer_url'], files={'file': ('wrong.mp4', b'x')}).status_code == 409
    assert client.post(sound['answer_url'], data={'choice': 'real_event', 'comment': 'Не тот тип'}).status_code == 409
    response = client.post(sound['answer_url'], data={'choice': 'example', 'comment': 'Эту фразу тоже читал'})
    assert response.status_code == 200
    summary = client.get(f'/inspections/{parent}/checklist/summary').json()
    assert summary['progress']['resolved'] == 2
    assert summary['tasks'][2]['resolution'] == 'not_applicable'
    assert not summary['all_tasks_resolved']
    answers = client.app.state.task_answers.list(parent)
    assert len(answers) == 2
    assert answers[0]['history'][0]['comment']


def test_only_two_question_routes_are_exposed(client):
    paths = client.get('/openapi.json').json()['paths']
    questions = {path: set(methods) for path, methods in paths.items() if '/questions' in path}
    assert questions == {'/inspections/{inspection_id}/questions': {'get'},
                         '/inspections/{inspection_id}/questions/{question_id}/answers': {'post'}}
    assert not any('/followups' in path or '/tasks/' in path for path in paths)


def test_legacy_motion_question_is_lazy_and_review_uses_connection(client):
    from app.application.followups import Followups
    from app.infrastructure.database.uow import SqlAlchemyUnitOfWorkFactory
    from tests.integration.test_followups import graph, prepare

    parent, engine, base, _ = setup_question(client, start=False)
    with Session(engine) as session:
        row = session.get(Checklist, parent)
        data = deepcopy(row.data)
        item = data['items'][0]
        item['source']['section_id'] = 'DEMO-05'
        item['action'] = 'Покажите непрерывный фрагмент с обеими сторонами соединения.'
        item['observation'] = {'event_kind': 'motion', 'target': 'люфт'}
        row.data = data
        session.commit()
    question, = client.get(base).json()
    assert question['expected_response'] == 'video'
    assert 'непрерывный' in question['question']
    assert client.app.state.followups.list(parent) == []
    url = question['answer_url']
    material = client.post(url, files={'file': ('video.mp4', b'test')}).json()['material_id']
    prepare(client, engine, material)
    flow, vision, _ = graph()
    Followups(SqlAlchemyUnitOfWorkFactory(engine), flow).review_material(material)
    assert 'обе стороны' in vision.evaluate.call_args.args[2]['keyword']
    assert client.get(base).json()[0]['expected_response'] == 'confirmation'
    assert client.post(url, data={'choice': 'rejected', 'comment': 'Видео прерывается'}).status_code == 200
    updated = client.get(base).json()[0]
    assert updated.pop('frame_checks') == [{'seconds': t, 'status': 'visible'} for t in (0, 1)]
    question.pop('frame_checks')
    assert updated == {**question, 'latest_material_id': material, 'attempt': 1, 'reason': 'Видео прерывается'}


def test_new_sections_support_human_decisions_without_section_rules(client):
    parent, engine, base, _ = setup_question(client, start=False)
    with Session(engine) as session:
        row = session.get(Checklist, parent)
        data = deepcopy(row.data)
        template = data['items'].pop()
        for kind in ['verification', 'confirmation', 'video']:
            item = deepcopy(template)
            item['source']['section_id'] = 'NEW'
            item.update(response_kind=kind, action='Маркировка читается?')
            data['items'].append(item)
        row.data = data
        session.commit()
    check, review, video = client.get(base).json()
    assert len({q['id'] for q in (check, review, video)}) == 3
    assert check['expected_response'] == 'text_choice'
    assert check['question'] == 'Маркировка читается?'
    assert review['expected_response'] == 'confirmation'
    assert video['expected_response'] == 'video'
    for question, value in [(check, 'uncertain'), (check, 'yes'), (review, 'accepted')]:
        assert client.post(question['answer_url'], data={'choice': value, 'comment': 'Проверил'}).status_code == 200
    assert client.get(f'/inspections/{parent}/checklist/summary').json()['progress']['resolved'] == 2


def test_rejected_direct_confirmation_requests_video(client):
    parent, engine, base, _ = setup_question(client, start=False)
    with Session(engine) as session:
        row = session.get(Checklist, parent)
        data = deepcopy(row.data)
        data['items'][0].update(response_kind='confirmation', action='Достаточно ли материалов?')
        row.data = data
        session.commit()
    question, = client.get(base).json()
    url = question['answer_url']
    response = client.post(url, data={'choice': 'rejected', 'comment': 'Нужен иной ракурс'})
    assert response.json()['next_action']['expected_response'] == 'video'
    assert client.post(url, files={'file': ('video.mp4', b'test')}).status_code == 202

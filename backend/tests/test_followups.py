from unittest.mock import Mock
import pytest
from app.application.followup_graph import build_followup_graph
from app.application.followups import Followups
from app.domain.inspection import ProcessingResult
from app.infrastructure.database.uow import SqlAlchemyUnitOfWorkFactory
from tests.helpers import process_inspection


def graph(visible=True, action='request_human_review'):
    vision, decision = Mock(), Mock()
    vision.evaluate.side_effect = lambda key, t, context: {'file_key': key, 'requested_timestamp_seconds': t,
        'status': 'visible' if visible else 'not_visible', 'evidence': 'Тестовая видимость', 'model': 'test'}
    decision.decide.return_value = {'action': action, 'reason': 'Тестовое решение', 'model': 'test'}
    return build_followup_graph(vision, decision), vision, decision


def setup_question(client, start=True):
    parent = client.post('/inspections', data={'documentation_profile': 'DEMO-HINGE-01@1.0'},
                         files={'file': ('original.mp4', b'fixture')}).json()['id']
    source = {'document_id': 'DEMO-REG-001', 'document_version': '1.0', 'model_id': 'DEMO-HINGE-01',
              'section_id': 'DEMO-04', 'text': 'Показать крепление', 'title': 'Крепёж', 'source_file': 'demo.md'}
    data = {'mode': 'rag_demo', 'profile': 'DEMO-HINGE-01@1.0', 'items': [{
        'observation': {'id': 'e1'}, 'source': source, 'action': 'Показать крепление',
        'status': 'недостаточно данных', 'reason': 'Не видно', 'generator_model': 'test'}],
        'observations_truncated': False}
    engine = client.app.state.session_factory.kw['bind']
    process_inspection(engine, parent, client.app.state.upload_dir,
                       lambda _: ProcessingResult('test', checklist_data=data))
    base = f'/inspections/{parent}/questions'
    if not start:
        return parent, engine, base, None
    state = client.app.state.followups.create(parent, 1)
    assert client.app.state.followups.create(parent, 1)['id'] == state['id']
    question = client.get(base).json()[0]
    return parent, engine, base, question['id']



def upload(client, base, question):
    response = client.post(f'{base}/{question}/answers', files={'file': ('new.mp4', b'fixture')})
    assert response.status_code == 202, response.text
    return response.json()['material_id']


def prepare(client, engine, material):
    from app.domain.inspection import InspectionStatus
    with SqlAlchemyUnitOfWorkFactory(engine)(material) as unit:
        row = unit.recordings.get(material)
        row.status = InspectionStatus.COMPLETED
        row.media_metadata = {'duration_seconds': 2, 'has_video': True, 'has_audio': False,
                              'audio_file_key': None, 'manifest_file_key': 'test.json',
                              'frames': [{'file_key': 'a.jpg', 'requested_timestamp_seconds': 0},
                                         {'file_key': 'b.jpg', 'requested_timestamp_seconds': 1}]}
        unit.recordings.save(row)
        unit.commit()


def test_full_cycle_persistence_restart_and_confirmation(client):
    parent, engine, base, question = setup_question(client)
    assert client.post(f'{base}/{question}/answers', data={'choice': 'accepted', 'comment': 'Вижу'}).status_code == 409
    material = upload(client, base, question)
    assert client.post(f'{base}/{question}/answers', files={'file': ('duplicate', b'x')}).status_code == 409
    prepare(client, engine, material)
    flow, vision, decision = graph()
    Followups(SqlAlchemyUnitOfWorkFactory(engine), flow).review_material(material)
    state = client.app.state.followups.list(parent)[0]
    assert state['status'] == 'needs_review'
    action = client.get(f'/inspections/{parent}/checklist/summary').json()['next_action']
    assert action['expected_response'] == 'confirmation'
    assert action['answer_url'] == f'{base}/{question}/answers'
    assert action['choices'][0]['value'] == 'accepted'
    assert state['history'][0]['graph']['decision']['action'] == 'request_human_review'
    Followups(SqlAlchemyUnitOfWorkFactory(engine), flow).review_material(material)
    assert decision.decide.call_count == 1
    assert vision.evaluate.call_count == 2
    response = client.post(f'{base}/{question}/answers', data={'choice': 'accepted', 'comment': 'Крепление видно'})
    assert response.status_code == 200
    assert client.get(base).json()[0]['status'] == 'closed'
    assert client.app.state.followups.list(parent)[0]['history'][-1]['human_review'] is True
    summary = client.get(f'/inspections/{parent}/checklist/summary').json()
    assert summary['tasks'][0]['resolved'] is True
    assert summary['tasks'][0]['initial_status'] == 'недостаточно данных'
    assert summary['progress']['resolved'] == 1
    assert summary['all_tasks_resolved'] is True
    assert client.get(f'/inspections/{parent}').json()['status'] == 'completed'


def test_guard_and_invalid_model_action():
    flow, _, _ = graph(visible=False)
    assert flow.invoke({'frames': [{'file_key': 'a', 'requested_timestamp_seconds': 0}]})['status'] == 'waiting_material'
    flow, _, _ = graph(action='close')
    with pytest.raises(ValueError):
        flow.invoke({'frames': [{'file_key': 'a', 'requested_timestamp_seconds': 0}]})


def test_empty_recording_does_not_call_models():
    flow, vision, decision = graph()
    assert flow.invoke({'frames': []})['status'] == 'waiting_material'
    vision.evaluate.assert_not_called()
    decision.decide.assert_not_called()


def test_bounded_retries_and_parent_scoping(client):
    parent, engine, base, question = setup_question(client)
    assert client.post(f'/inspections/00000000-0000-0000-0000-000000000000/questions/{question}/answers', data={'choice': 'example', 'comment': 'test'}).status_code == 404
    material = upload(client, base, question)
    prepare(client, engine, material)
    broken = Mock()
    broken.invoke.side_effect = RuntimeError('Model unavailable')
    service = Followups(SqlAlchemyUnitOfWorkFactory(engine), broken)
    for _ in range(4):
        service.review_material(material)
    state = client.app.state.followups.list(parent)[0]
    assert state['status'] == 'failed'
    assert state['attempts'] == 3
    assert broken.invoke.call_count == 3
    assert upload(client, base, question) != material


def test_qwen_decision_is_schema_limited_and_validated(monkeypatch):
    import json
    import httpx
    from app.infrastructure.vision.followup_decision import QwenFollowupDecisionMaker
    requests = []
    def respond(request):
        payload = json.loads(request.read())
        requests.append(payload)
        content = {'action': 'close', 'reason': 'Нельзя закрывать автоматически'}
        return httpx.Response(200, json={'model': 'test', 'choices': [
            {'finish_reason': 'stop', 'message': {'content': json.dumps(content)}}]})
    client = httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(respond))
    monkeypatch.setenv('QWEN_URL', 'http://qwen')
    monkeypatch.setattr('app.infrastructure.vision.followup_decision.httpx.Client', lambda **kwargs: client)
    with pytest.raises(ValueError):
        QwenFollowupDecisionMaker().decide({'assessments': []})
    assert requests[0]['structured_outputs']['json']['properties']['action']['enum'] == [
        'request_more_material', 'request_human_review']



def test_automatic_question_after_completed_recording_and_clear_response(client):
    from app.bootstrap import build_process_inspection
    parent, engine, base, _ = setup_question(client, start=False)
    process = build_process_inspection(engine, client.app.state.upload_dir)
    process(parent)  # Completed recording: recover/create the missing question, no model rerun.
    process(parent)  # Duplicate Rabbit delivery must not create another question.
    questions = client.get(base).json()
    assert len(questions) == 1
    question = questions[0]
    summary = client.get(f'/inspections/{parent}/checklist/summary').json()
    assert summary['requires_your_response'] is True
    action = summary['next_action']
    assert action['question'] == question['question']
    assert action['expected_response'] == 'video'
    assert action['answer_url'] == f"{base}/{question['id']}/answers"
    assert question['id'] != parent
    # Following the supplied URL is sufficient; the user need not reconstruct IDs.
    response = client.post(action['answer_url'], files={'file': ('answer.mp4', b'fixture')})
    assert response.status_code == 202
    summary = client.get(f'/inspections/{parent}/checklist/summary').json()
    assert summary['requires_your_response'] is False
    assert summary['next_action'] is None
    assert summary['questions'][0]['answer_url'] is None
    assert 'обрабатывается' in summary['questions'][0]['question']


def test_workflow_counts_recordings_and_escalates_to_human(client):
    parent, engine, base, key = setup_question(client)
    path = f'/inspections/{parent}'
    flow, _, _ = graph(visible=False)
    service = Followups(SqlAlchemyUnitOfWorkFactory(engine), flow)
    assert client.get(path).json()['workflow_status'] == 'waiting_for_user'
    assert client.get(base).json()[0]['attempt'] == 0
    for attempt in range(1, 4):
        material = upload(client, base, key)
        inspection = client.get(path).json()
        assert inspection['status'] == 'completed'
        assert inspection['workflow_status'] == 'analyzing_response'
        assert not inspection['requires_your_response']
        assert client.get(base).json()[0]['reason'] is None
        prepare(client, engine, material)
        service.review_material(material)
        service.review_material(material)
        question, = client.get(base).json()
        assert question['attempt'] == attempt
        assert '0 из 2' in question['reason']
        assert question['expected_response'] == ('video' if attempt < 3 else 'confirmation')
    assert question['status'] == 'needs_review'
    assert 'вручную' in question['question']
    assert client.get(path).json()['workflow_status'] == 'needs_review'
    assert client.get(path + '/checklist/summary').json()['workflow_status'] == 'needs_review'
    assert client.get(path + '/checklist').json()['inspection']['workflow_status'] == 'needs_review'
    assert client.post(question['answer_url'], files={'file': ('extra.mp4', b'test')}).status_code == 409
    response = client.post(question['answer_url'], data={'choice': 'accepted', 'comment': 'Проверено вручную'})
    assert response.json()['workflow_status'] == 'resolved'
    item = next(i for i in client.get('/inspections').json() if i['id'] == parent)
    assert item['workflow_status'] == 'resolved'
    assert item['progress']['remaining'] == 0
    assert item['progress']['resolved'] == 1


def test_decision_reason_and_legacy_review():
    from app.domain.workflow import decision_reason, review_policy, video_attempt
    result = {'status': 'waiting_material', 'decision': {'reason': 'Нужен общий план'},
              'assessments': [{'status': 'visible', 'requested_timestamp_seconds': t} for t in (1, 2)]}
    state = {'task': {'action': 'Покажите соединение'}, 'status': 'waiting_material',
             'history': [{'material_id': str(n), 'graph': result} for n in (1, 2, 2)]}
    assert '2 из 2' in decision_reason(state) and 'другой ракурс' in decision_reason(state)
    assert video_attempt(state) == 2
    assert review_policy(state)['status'] == 'waiting_material'
    state['history'].append({'material_id': '3', 'graph': result})
    assert review_policy(state)['status'] == 'needs_review'
    assert state['status'] == 'waiting_material'
    state['history'].append({'human_review': False, 'comment': 'Другой ракурс'})
    assert review_policy(state)['status'] == 'waiting_material'


def test_review_does_not_repeat_contradictory_model_explanation(client):
    parent, engine, base, key = setup_question(client)
    material = upload(client, base, key)
    prepare(client, engine, material)
    flow, _, decision = graph()
    decision.decide.return_value = {'action': 'request_human_review', 'reason': 'Ничего не видно. ' * 10}
    Followups(SqlAlchemyUnitOfWorkFactory(engine), flow).review_material(material)
    url = f'/inspections/{parent}/checklist/summary'
    summary = client.get(url).json()
    q = summary['next_action']
    assert '2 из 2' in q['reason'] and 'Ничего' not in q['reason']
    assert len(q['frame_checks']) == 2 and q['latest_material_id'] == material
    assert 'подтвердите' in summary['report']['next_step']
    client.post(q['answer_url'], data={'choice': 'accepted', 'comment': 'Проверено'})
    report = client.get(url).json()['report']
    assert report['next_step'] is None and 'закрыты' in report['outcome']
    assert 'Человек подтвердил' in str(report['findings'])
    assert '2 из 2' in str(report['findings'])


def test_motion_summary_preserves_both_statements():
    from app.domain.inspection_report import inspection_report
    inspection = Mock(event_observations=[
        {'keyword': 'люфт', 'statement': 'Люфт не обнаружен', 'start_seconds': 15},
        {'keyword': 'люфт', 'statement': 'Вот эта фигня имеет люфт', 'start_seconds': 46}])
    summary = {'progress': {'total': 0, 'processing': 0, 'unsupported': 0},
               'message': 'Без профиля', 'next_action': None, 'incomplete': False}
    report = inspection_report(inspection, summary)
    assert 'об одном ли' in report['findings'][0]
    assert [h['seconds'] for h in report['highlights']] == [15, 46]
    inspection.event_observations[1]['statement'] = 'Есть ли люфт?'
    assert 'об одном ли' not in str(inspection_report(inspection, summary))

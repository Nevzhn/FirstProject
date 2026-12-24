import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from app.application.checklist import BuildChecklist
from app.domain.inspection import ProcessingResult
from app.domain.documentation import SearchHit
from app.infrastructure.retrieval.markdown import load_regulation
from app.infrastructure.vision.checklist import propose_check
from app.infrastructure.vision.qwen import VisionError

PROFILE = 'DEMO-HINGE-01@1.0'
DEMO = Path(__file__).resolve().parents[2] / 'data/documents/DEMO-HINGE-01_v1.md'


def result():
    return ProcessingResult('old',transcription={'segments':[{'start_seconds':1,'end_seconds':2,'text':'Сообщаю о люфте крепления'}]})


def test_no_profile_does_not_query_or_generate():
    index, writer = Mock(), Mock()
    output=BuildChecklist(index,writer)(result(),None)
    assert output.checklist_data['mode']=='missing_profile'
    index.search.assert_not_called()
    writer.propose.assert_not_called()


def test_sources_are_attached_and_uncertainty_preserved():
    source=load_regulation(DEMO)[4]
    index, writer=Mock(),Mock()
    index.search.return_value=[SearchHit(source,0.9)]
    writer.propose.return_value={'status':'недостаточно данных','action':'Запросить непрерывное видео соединения.',
                                'reason':'Люфт сообщён тестировщиком, но не проверен.', 'source_section_id':'DEMO-05','model':'qwen-vl'}
    output=BuildChecklist(index,writer)(result(),PROFILE)
    assert output.checklist_data['items'][0]['source']['text']==source.text
    assert output.checklist_data['items'][0]['observation']['statement']=='Сообщаю о люфте крепления'
    assert 'DEMO-05' in output.text
    assert output.checklist_data['generation_review_required'] is True


@pytest.mark.parametrize('status,section',[('проверено человеком','DEMO-05'),('требуется проверка','FAKE-99')])
def test_invented_source_and_manual_status_rejected(status,section):
    index,writer=Mock(),Mock()
    index.search.return_value=[SearchHit(load_regulation(DEMO)[4],0.9)]
    writer.propose.return_value={'status':status,'source_section_id':section}
    with pytest.raises(ValueError):
        BuildChecklist(index,writer)(result(),PROFILE)


def test_text_only_qwen_request_has_only_retrieved_sources():
    source=load_regulation(DEMO)[4]
    def respond(request):
        payload=json.loads(request.read())
        data=json.loads(payload['messages'][1]['content'])
        assert data['sources'][0]['section_id']=='DEMO-05'
        assert payload['structured_outputs']['json']['properties']['source_section_id']['enum']==['DEMO-05']
        content={'status':'недостаточно данных','action':'Запросить видео.','reason':'Нет подтверждения движения.','source_section_id':'DEMO-05'}
        return httpx.Response(200,json={'model':'qwen-vl','choices':[{'finish_reason':'stop','message':{'content':json.dumps(content)}}]})
    with httpx.Client(base_url='http://qwen/',transport=httpx.MockTransport(respond)) as client:
        assert propose_check({'statement':'Люфт'},[source],client=client)['source_section_id']=='DEMO-05'


def test_checklist_saved_with_profile(client,media_recording,mock_transcriber,monkeypatch):
    from tests.helpers import process_inspection
    source=load_regulation(DEMO)[4]
    index=Mock()
    index.search.return_value=[SearchHit(source,0.9)]
    monkeypatch.setattr('app.bootstrap.build_documentation_index',lambda:index)
    monkeypatch.setattr('app.infrastructure.vision.checklist.propose_check',lambda observation,sources:{
        'status':'недостаточно данных','action':'Запросить уточнение.','reason':'Данных недостаточно.',
        'source_section_id':'DEMO-05','model':'test'})
    response=client.post('/inspections',data={'documentation_profile':PROFILE},files={'file':('video.mp4',media_recording.read_bytes())})
    assert response.status_code==202
    inspection_id=response.json()['id']
    process_inspection(client.app.state.session_factory.kw['bind'],inspection_id,client.app.state.upload_dir)
    checklist=client.get(f'/inspections/{inspection_id}/checklist').json()
    assert checklist['inspection']['documentation_profile']==PROFILE
    assert checklist['inspection']['prosthesis_model'] is None
    assert checklist['data']['mode']=='rag_demo'
    assert checklist['data']['items'][0]['source']['section_id']=='DEMO-05'
    summary=client.get(f'/inspections/{inspection_id}/checklist/summary')
    assert summary.status_code==200
    assert summary.json()['tasks'][0]['action']=='Запросить уточнение.'
    assert summary.json()['details_url']==f'/inspections/{inspection_id}/checklist'
    assert checklist['data']['items'][0]['details'][0]['observation']
    assert client.post('/inspections',data={'documentation_profile':'REAL-PROSTHESIS'},files={'file':('test',b'x')}).status_code==422


def test_related_targets_in_same_utterance_are_grouped():
    from app.domain.checklist import observations_for_checklist
    shared = {'statement': 'Показываю крепления и винты', 'statement_start_seconds': 12,
              'statement_end_seconds': 15, 'status': 'not_visible', 'frame_assessments': []}
    output, truncated = observations_for_checklist(ProcessingResult('', event_observations=[
        {**shared, 'event_id': 'event_1', 'keyword': 'крепления'},
        {**shared, 'event_id': 'event_2', 'keyword': 'винты'},
        {**shared, 'event_id': 'event_3', 'keyword': 'люфт'},
    ]))
    assert len(output) == 2
    assert output[0]['event_ids'] == ['event_1', 'event_2']
    assert output[1]['event_kind'] == 'motion'
    assert truncated is False


@pytest.mark.parametrize('keyword,kind,section,expected', [
    ('винт', 'visual', 'DEMO-04', 'с другого ракурса'),
    ('люфт', 'motion', 'DEMO-05', 'непрерывный видеофрагмент'),
    ('щелчок', 'audio', 'DEMO-06', 'Прослушайте аудиофрагмент'),
])
def test_demo_actions_are_grounded_and_do_not_use_llm(keyword, kind, section, expected):
    from app.domain.demo_actions import propose_demo_action
    sources = load_regulation(DEMO)
    observation = {'target': keyword, 'event_kind': kind, 'statement': 'Учебное наблюдение'}
    proposal = propose_demo_action(observation, sources)
    source = next(s for s in sources if s.section_id == section)
    assert expected in proposal['action']
    assert proposal['requirement_quote'] in source.text
    assert proposal['proposal_origin'] == 'demo_policy'
    assert 'кадр' not in proposal['reason'] if kind == 'audio' else True
    with pytest.raises(ValueError):
        propose_demo_action(observation, [])


def test_conditional_sound_requires_clarification_not_confirmation():
    from app.domain.demo_actions import propose_demo_action
    proposal = propose_demo_action({'target': 'щелчок', 'event_kind': 'audio',
        'statement_kind': 'conditional'}, load_regulation(DEMO))
    assert 'Уточните' in proposal['action']
    assert proposal['status'] == 'недостаточно данных'


def test_demo_policy_is_used_by_application():
    index, writer = Mock(), Mock()
    index.search.return_value = [SearchHit(s, 0.9) for s in load_regulation(DEMO)]
    event = {'event_id': 'event_0', 'keyword': 'щелчок', 'statement': 'Если слышишь звук, слышен щелчок',
             'statement_kind': 'conditional', 'statement_start_seconds': 33, 'statement_end_seconds': 49,
             'status': 'uncertain', 'frame_assessments': []}
    output = BuildChecklist(index, writer)(ProcessingResult('', event_observations=[event]), PROFILE)
    item = output.checklist_data['items'][0]
    assert item['proposal_origin'] == 'demo_policy'
    assert item['observation']['statement_kind'] == 'conditional'
    assert item['requirement_quote'] in item['source']['text']
    writer.propose.assert_not_called()


def test_agent_can_expand_search_once_and_select_response():
    index, writer = Mock(), Mock()
    first, second = load_regulation(DEMO)[:2]
    index.search.side_effect = [[SearchHit(first, .7)], [SearchHit(second, .8)]]
    writer.propose.side_effect = [{'response_kind': 'search'}, {
        'response_kind': 'verification', 'action': 'Маркировка видна?', 'reason': 'Нужна проверка',
        'model': 'test', 'status': 'требуется проверка', 'source_section_id': second.section_id}]
    item = BuildChecklist(index, writer)(result(), PROFILE).checklist_data['items'][0]
    assert item['response_kind'] == 'verification'
    assert item['source']['section_id'] == second.section_id
    assert [call.args[-1] for call in index.search.call_args_list] == [3, 6]


@pytest.mark.parametrize('action, count', [('search', 2), ('approve', 1)])
def test_agent_limits_search_and_rejects_approval(action, count):
    index, writer = Mock(), Mock()
    index.search.return_value = [SearchHit(load_regulation(DEMO)[0], .8)]
    writer.propose.return_value = {'response_kind': action}
    with pytest.raises(ValueError):
        BuildChecklist(index, writer)(result(), PROFILE)
    assert index.search.call_count == count

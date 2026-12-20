import json
from unittest.mock import Mock

import httpx
import pytest

from app.domain.event_observations import event_context, summarize_event
from app.domain.inspection import PreparedRecording
from app.application.processing import AnalyzeRecording
from app.infrastructure.vision.qwen import evaluate_frame, VisionError


def context():
    return {'keyword': 'логотип', 'word': 'логотип', 'start_seconds': 21.2, 'end_seconds': 21.8,
            'frame_timestamps': [21, 22]}


def test_utterance_matches_word_not_nearby_speech():
    speech = {'segments': [{'start_seconds': 20, 'end_seconds': 23, 'text': 'Показываю логотип Lenovo'},
                           {'start_seconds': 23, 'end_seconds': 25, 'text': 'Показываю себя'}]}
    event = event_context(context(), speech, 0)
    assert event['statement'] == 'Показываю логотип Lenovo'
    assert event_context(context(), None, 0)['statement'] == 'логотип'


def test_structured_request_is_about_target_on_both_attempts(tmp_path):
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg')
    event = {**context(), 'statement': 'Показываю логотип Lenovo'}
    requests = []
    def respond(request):
        payload = json.loads(request.read())
        requests.append(payload)
        prompt = payload['messages'][0]['content'][0]['text']
        assert event['statement'] in prompt and event['keyword'] in prompt
        assert payload['structured_outputs']['json']['properties']['status']['enum'] == ['visible', 'not_visible', 'uncertain']
        first = len(requests) == 1
        return httpx.Response(200, json={'model': 'qwen', 'choices': [{'finish_reason': 'length' if first else 'stop',
            'message': {'content': '{}' if first else json.dumps({'status': 'visible', 'evidence': 'На корпусе читается Lenovo.'})}}]})
    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(respond)) as client:
        result = evaluate_frame(path, event, client=client)
    assert result['status'] == 'visible'
    assert len(requests) == 2


@pytest.mark.parametrize('content', ['not JSON', '{"status":"confirmed","evidence":"yes"}', '{"status":"visible","evidence":" "}'])
def test_invalid_verdict_not_saved(tmp_path, content):
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg')
    payload = {'model': 'qwen', 'choices': [{'finish_reason': 'stop', 'message': {'content': content}}]}
    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))) as client:
        with pytest.raises(VisionError):
            evaluate_frame(path, {**context(), 'statement': 'Логотип'}, client=client)


def test_uncertainty_and_nonvisual_claims():
    assert summarize_event(context(), [])['status'] == 'uncertain'
    assert summarize_event(context(), [{'status': 'not_visible'}, {'status': 'uncertain'}])['status'] == 'uncertain'
    assert summarize_event(context(), [{'status': 'visible'}])['status'] == 'visible'
    assert summarize_event({**context(), 'keyword': 'люфт'}, [{'status': 'visible'}])['status'] == 'uncertain'


def test_event_frames_use_evaluation_not_generic_captions():
    media, speech, vision = Mock(), Mock(), Mock()
    media.prepare.return_value = PreparedRecording(30, {'audio_file_key': 'audio', 'frames': [
        {'file_key': 'overview', 'requested_timestamp_seconds': 0},
        {'file_key': 'logo21', 'requested_timestamp_seconds': 21},
        {'file_key': 'logo22', 'requested_timestamp_seconds': 22}], 'keyword_events': [context()]})
    speech.transcribe.return_value = {'segments': [{'start_seconds': 20, 'end_seconds': 23, 'text': 'Показываю логотип Lenovo'}]}
    vision.evaluate.side_effect = lambda key, t, event: {'file_key': key, 'requested_timestamp_seconds': t, 'status': 'visible', 'evidence': 'Виден логотип', 'model': 'test'}
    result = AnalyzeRecording(media, speech, vision)('video')
    vision.describe.assert_called_once_with('overview', 0)
    assert vision.evaluate.call_count == 2
    assert result.event_observations[0]['statement'] == 'Показываю логотип Lenovo'
    assert result.event_observations[0]['status'] == 'visible'
    assert result.event_observations[0]['assessment_scope'] == 'target_visibility'


def test_long_segment_keeps_target_clause_and_original():
    event = {**context(), 'keyword': 'винт', 'word': 'винт', 'start_seconds': 22, 'end_seconds': 23}
    full = 'Часть крепления закрыта рукой, винт не виден. Проверяю, есть ли люфт.'
    result = event_context(event, {'segments': [{'start_seconds': 16, 'end_seconds': 31, 'text': full}]}, 0)
    assert result['statement'] == 'винт не виден'
    assert result['full_statement'] == full
    assert result['event_kind'] == 'visual'


def test_audio_event_does_not_call_frame_evaluation():
    media, speech, vision = Mock(), Mock(), Mock()
    media.prepare.return_value = PreparedRecording(30, {'audio_file_key': 'audio', 'frames': [
        {'file_key': 'frame', 'requested_timestamp_seconds': 21}],
        'keyword_events': [{**context(), 'keyword': 'щелчок', 'word': 'щелчок'}]})
    speech.transcribe.return_value = None
    result = AnalyzeRecording(media, speech, vision)('video')
    vision.evaluate.assert_not_called()
    assert result.event_observations[0]['assessment_scope'] == 'audio_review'
    assert result.event_observations[0]['status'] == 'uncertain'
    assert result.event_observations[0]['frame_assessments'] == []


def test_condition_is_not_dropped_when_target_is_after_comma():
    text = 'Если действительно слышишь звук, при движении слышен щёлчок. Показываю ноутбук.'
    event = {**context(), 'keyword': 'щелчок', 'word': 'щёлчок'}
    result = event_context(event, {'segments': [{'start_seconds': 20, 'end_seconds': 25, 'text': text}]}, 0)
    assert result['statement'].startswith('Если действительно слышишь звук,')
    assert result['statement_kind'] == 'conditional'
    assert result['full_statement'] == text


def test_condition_in_other_sentence_does_not_change_direct_report():
    text = 'Если надо, покажу ноутбук. При движении слышен щелчок.'
    event = {**context(), 'keyword': 'щелчок', 'word': 'щелчок'}
    result = event_context(event, {'segments': [{'start_seconds': 20, 'end_seconds': 25, 'text': text}]}, 0)
    assert result['statement_kind'] == 'unclassified'
    assert 'Если' not in result['statement']


@pytest.mark.parametrize('keyword', ['люфт', 'обе стороны соединения одновременно'])
def test_motion_targets_physical_joint(tmp_path, keyword):
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg')

    def respond(request):
        prompt = json.loads(request.read())['messages'][0]['content'][0]['text']
        assert 'две соединённые детали и место их стыка' in prompt
        assert 'обе детали и место их соединения различимы одновременно' in prompt
        return httpx.Response(200, json={'model': 'test', 'choices': [{'finish_reason': 'stop',
            'message': {'content': json.dumps({'status': 'uncertain', 'evidence': 'Ракурс неясен'})}}]})

    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(respond)) as client:
        evaluate_frame(path, {'keyword': keyword, 'statement': 'Проверяю люфт'}, client=client)

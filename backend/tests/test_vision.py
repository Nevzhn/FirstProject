import base64
import json
from unittest.mock import Mock

import httpx
import pytest

from app.application.processing import AnalyzeRecording
from app.domain.inspection import PreparedRecording
from app.infrastructure.vision.qwen import describe_frame, VisionError


def test_image_request_and_response(tmp_path):
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg-bytes')
    def respond(request):
        assert request.url.path == '/v1/chat/completions'
        payload = json.loads(request.read())
        assert payload['model'] == 'qwen-vl'
        content = payload['messages'][0]['content']
        assert len(content) == 2
        assert base64.b64decode(content[1]['image_url']['url'].split(',')[1]) == b'jpeg-bytes'
        return httpx.Response(200, json={'model': 'qwen-vl', 'choices': [{'message': {'content': 'Виден ноутбук.'}, 'finish_reason': 'stop'}]})
    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(respond)) as client:
        assert describe_frame(path, client=client)['description'] == 'Виден ноутбук.'


@pytest.mark.parametrize('status,payload', [
    (503, {}), (200, {'choices': []}),
    (200, {'model': 'qwen', 'choices': [{'message': {'content': 'Обрезано'}, 'finish_reason': 'length'}]}),
    (200, {'model': 'qwen', 'choices': [{'message': {'content': '  '}, 'finish_reason': 'stop'}]}),
])
def test_failed_or_incomplete_responses(tmp_path, status, payload):
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg')
    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(lambda _: httpx.Response(status, json=payload))) as client:
        with pytest.raises(VisionError):
            describe_frame(path, client=client)


def test_audio_only_skips_vision():
    media, speech, vision = Mock(), Mock(), Mock()
    media.prepare.return_value = PreparedRecording(10, {'audio_file_key': 'audio.wav', 'frames': []})
    speech.transcribe.return_value = {'text': 'Речь'}
    result = AnalyzeRecording(media, speech, vision)('video')
    assert result.visual_observations == []
    vision.describe.assert_not_called()


def test_frames_processed_after_speech_in_order():
    order = []
    media, speech, vision = Mock(), Mock(), Mock()
    media.prepare.return_value = PreparedRecording(20, {'audio_file_key': 'audio.wav', 'frames': [
        {'file_key': 'frame0.jpg', 'requested_timestamp_seconds': 0},
        {'file_key': 'frame1.jpg', 'requested_timestamp_seconds': 10},
    ]})
    speech.transcribe.side_effect = lambda _: order.append('speech') or {'text': 'Речь'}
    vision.describe.side_effect = lambda key, time: order.append(key) or {'description': key}
    result = AnalyzeRecording(media, speech, vision)('video')
    assert order == ['speech', 'frame0.jpg', 'frame1.jpg']
    assert len(result.visual_observations) == 2


def test_visual_descriptions_saved_in_api(client, media_recording, mock_transcriber):
    from tests.helpers import process_inspection
    inspection_id = client.post('/inspections', files={'file': ('video.mp4', media_recording.read_bytes())}).json()['id']
    process_inspection(client.app.state.session_factory.kw['bind'], inspection_id, client.app.state.upload_dir)
    item = client.get('/inspections/' + inspection_id).json()
    assert item['status'] == 'completed'
    assert item['visual_observations'][0]['description'] == 'Тестовый кадр'
    assert item['visual_observations'][0]['requested_timestamp_seconds'] == 0
    assert item['visual_observations'][0]['file_key'] == item['media_metadata']['frames'][0]['file_key']


def test_truncated_frame_retried_locally(tmp_path, monkeypatch):
    monkeypatch.setenv('QWEN_MAX_TOKENS', '512')
    monkeypatch.setenv('QWEN_RETRY_MAX_TOKENS', '1024')
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg')
    requests = []
    def respond(request):
        requests.append(json.loads(request.read()))
        first = len(requests) == 1
        return httpx.Response(200, json={'model': 'qwen', 'choices': [{
            'message': {'content': 'Обрезано' if first else 'Виден ноутбук.'},
            'finish_reason': 'length' if first else 'stop',
        }]})
    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(respond)) as client:
        result = describe_frame(path, client=client)
    assert result['description'] == 'Виден ноутбук.'
    assert [r['max_tokens'] for r in requests] == [512, 1024]
    assert requests[0]['messages'][0]['content'][1] == requests[1]['messages'][0]['content'][1]


def test_repeated_truncation_is_bounded(tmp_path):
    path = tmp_path / 'frame.jpg'
    path.write_bytes(b'jpeg')
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={'model': 'qwen', 'choices': [{'message': {'content': 'Часть'}, 'finish_reason': 'length'}]})
    with httpx.Client(base_url='http://qwen/', transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(VisionError, match='frame.jpg'):
            describe_frame(path, client=client)
    assert len(requests) == 2

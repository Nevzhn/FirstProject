import io
import wave

import httpx
import pytest

from app.infrastructure.asr.gigaam import transcribe_audio, TranscriptionError


def make_wav(path, seconds):
    with wave.open(str(path), 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b'\x00\x00' * int(seconds * 16000))


def test_long_audio_sent_once_and_server_offsets_preserved(tmp_path):
    path = tmp_path / 'long.wav'
    make_wav(path, 45.25)
    durations = []
    def respond(request):
        assert request.url.path == '/transcribe'
        payload = request.read()
        # Recover WAV from multipart to verify actual transmitted chunk sizes.
        begin = payload.index(b'RIFF')
        size = int.from_bytes(payload[begin + 4:begin + 8], 'little') + 8
        with wave.open(io.BytesIO(payload[begin:begin + size])) as wav:
            duration = wav.getnframes() / wav.getframerate()
        durations.append(duration)
        return httpx.Response(200, json={'text': 'Речь', 'model': 'v3_e2e_ctc', 'duration_seconds': duration, 'segments': [{'start_seconds': 2.5, 'end_seconds': 12.7, 'text': 'Речь'}]})
    with httpx.Client(base_url='http://gigaam/', transport=httpx.MockTransport(respond)) as client:
        result = transcribe_audio(path, client=client)
    assert durations == [45.25]
    assert result['segments'][0]['start_seconds'] == 2.5
    assert result['segments'][0]['end_seconds'] == 12.7
    assert result['text'] == 'Речь'


@pytest.mark.parametrize('status,payload', [(503, {}), (422, {}), (200, {'text': 42}), (200, {'text': 'x', 'duration_seconds': 1})])
def test_http_and_schema_errors(tmp_path, status, payload):
    path = tmp_path / 'audio.wav'
    make_wav(path, 1)
    with httpx.Client(base_url='http://gigaam/', transport=httpx.MockTransport(lambda _: httpx.Response(status, json=payload))) as client:
        with pytest.raises(TranscriptionError):
            transcribe_audio(path, client=client)


def test_timeout_is_retryable(tmp_path):
    path = tmp_path / 'audio.wav'
    make_wav(path, 1)
    def respond(request):
        raise httpx.ReadTimeout('timeout', request=request)
    with httpx.Client(base_url='http://gigaam/', transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(TranscriptionError):
            transcribe_audio(path, client=client)


def test_missing_url_is_explicit(tmp_path, monkeypatch):
    monkeypatch.delenv('GIGAAM_URL', raising=False)
    with pytest.raises(TranscriptionError, match='GIGAAM_URL'):
        transcribe_audio(tmp_path / 'audio.wav')


def test_transcription_is_saved_in_api(client, media_recording, monkeypatch, mock_transcriber):
    from tests.helpers import process_inspection
    transcript = {'text': 'Проверка', 'model': 'v3_e2e_ctc', 'duration_seconds': 1, 'segments': [{'start_seconds': 0, 'end_seconds': 1, 'text': 'Проверка'}]}
    monkeypatch.setattr('app.infrastructure.asr.gigaam.transcribe_audio', lambda _: transcript)
    inspection_id = client.post('/inspections', files={'file': ('test.mp4', media_recording.read_bytes())}).json()['id']
    process_inspection(client.app.state.session_factory.kw['bind'], inspection_id, client.app.state.upload_dir)
    item = client.get(f'/inspections/{inspection_id}').json()
    assert item['status'] == 'completed'
    assert item['transcription'] == {**transcript, 'words': None}


@pytest.mark.parametrize('segments', [
    [{'start_seconds': 2, 'end_seconds': 1, 'text': 'bad'}],
    [{'start_seconds': 0, 'end_seconds': 20, 'text': 'bad'}],
])
def test_invalid_server_timestamps_rejected(tmp_path, segments):
    path = tmp_path / 'audio.wav'
    make_wav(path, 1)
    payload = {'text': 'bad', 'duration_seconds': 1, 'model': 'v3_e2e_ctc', 'segments': segments}
    with httpx.Client(base_url='http://gigaam/', transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))) as client:
        with pytest.raises(TranscriptionError):
            transcribe_audio(path, client=client)

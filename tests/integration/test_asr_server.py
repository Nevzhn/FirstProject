"""Server contract tests: fake model, no CUDA or weight downloads."""
import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest
from fastapi.testclient import TestClient

source = Path(__file__).resolve().parents[2] / 'gigaam-server' / 'server.py'
spec = importlib.util.spec_from_file_location('gigaam_http_server', source)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def wav_bytes(seconds=45):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b'\x00\x00' * int(16000 * seconds))
    return buffer.getvalue()


class FakeModel:
    def __init__(self, segments):
        self.segments = segments
        self.calls = 0

    def transcribe_longform(self, path, **kwargs):
        self.calls += 1
        assert kwargs['fr_batch_size'] == 1
        assert kwargs['word_timestamps'] is True
        assert kwargs['strict_limit_duration'] == 30
        assert callable(kwargs['vad'])
        with wave.open(path) as audio:
            assert audio.getnframes() / audio.getframerate() == 45
        return SimpleNamespace(segments=self.segments)


def test_longform_and_timestamps():
    model = FakeModel([SimpleNamespace(start=2.5, end=12.7, text='Речь', words=[SimpleNamespace(start=3, end=3.5, text='Речь')])])
    with TestClient(server.create_app(lambda: (model, object()))) as client:
        assert client.get('/health').json()['mode'] == 'longform'
        response = client.post('/transcribe', files={'file': ('long.wav', wav_bytes())})
    assert response.status_code == 200
    assert response.json()['duration_seconds'] == 45
    assert response.json()['segments'] == [{'start_seconds': 2.5, 'end_seconds': 12.7, 'text': 'Речь'}]
    assert response.json()['words'] == [{'start_seconds': 3, 'end_seconds': 3.5, 'text': 'Речь'}]
    assert model.calls == 1


def test_silence_returns_empty_result():
    with TestClient(server.create_app(lambda: (FakeModel([]), object()))) as client:
        response = client.post('/transcribe', files={'file': ('silence.wav', wav_bytes())})
    assert response.status_code == 200
    assert response.json()['text'] == ''
    assert response.json()['segments'] == []


@pytest.mark.parametrize('content,max_bytes,max_seconds,status', [
    (b'not WAV', 200, 3600, 422),
    (wav_bytes(1), 100, 3600, 413),
    (wav_bytes(2), 100000, 1, 422),
    (wav_bytes(1)[:-10], 100000, 3600, 422),
])
def test_rejected_input_does_not_run_model(content, max_bytes, max_seconds, status):
    model = FakeModel([])
    with TestClient(server.create_app(lambda: (model, object()), max_audio_seconds=max_seconds, max_upload_bytes=max_bytes)) as client:
        assert client.post('/transcribe', files={'file': ('bad.wav', content)}).status_code == status
    assert model.calls == 0

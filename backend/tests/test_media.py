import json
import subprocess
import wave
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.infrastructure.media.ffmpeg import prepare_recording, InvalidRecording
from app.infrastructure.database.models import Inspection, OutboxMessage
from tests.helpers import process_inspection


def test_video_and_audio_preparation(media_recording, tmp_path):
    uploads = tmp_path / 'data' / 'uploads'
    uploads.mkdir(parents=True)
    source = uploads / 'recording'
    source.write_bytes(media_recording.read_bytes())
    result = prepare_recording(source)
    assert result.duration_seconds == pytest.approx(1, abs=0.1)
    metadata = result.metadata
    assert metadata['has_video'] and metadata['has_audio']
    root = uploads.parent
    with wave.open(str(root / metadata['audio_file_key'])) as audio:
        assert audio.getnchannels() == 1
        assert audio.getframerate() == 16000
        assert audio.getsampwidth() == 2
    assert len(metadata['frames']) == 1
    assert metadata['frames'][0]['requested_timestamp_seconds'] == 0
    assert (root / metadata['frames'][0]['file_key']).read_bytes().startswith(b'\xff\xd8')
    assert json.loads((root / metadata['manifest_file_key']).read_text()) == metadata
    # Retrying produces a complete set in the same location.
    assert prepare_recording(source).metadata == metadata
    assert not list((root / 'artifacts').glob('.*'))


@pytest.mark.parametrize('kind', ['audio', 'silent_video'])
def test_single_stream_recordings(media_recording, tmp_path, kind):
    source = tmp_path / ('only.wav' if kind == 'audio' else 'silent.mp4')
    options = ['-vn', '-c:a', 'pcm_s16le'] if kind == 'audio' else ['-an', '-c:v', 'copy']
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(media_recording), *options, str(source)], check=True, timeout=30)
    result = prepare_recording(source)
    assert result.metadata['has_audio'] == (kind == 'audio')
    assert result.metadata['has_video'] == (kind != 'audio')
    assert bool(result.metadata['frames']) == (kind != 'audio')


def test_bad_file_fails_without_retry(client):
    inspection_id = client.post('/inspections', files={'file': ('fake.mp4', b'not a video')}).json()['id']
    factory = client.app.state.session_factory
    process_inspection(factory.kw['bind'], inspection_id, client.app.state.upload_dir)
    response = client.get(f'/inspections/{inspection_id}').json()
    assert response['status'] == 'failed'
    with factory() as session:
        assert session.get(Inspection, inspection_id).attempts == 1
        messages = session.scalars(select(OutboxMessage)).all()
        assert len(messages) == 2
        assert any(m.destination == 'inspections.failed' for m in messages)
    assert client.get(f'/inspections/{inspection_id}/checklist').status_code == 409


def test_actual_duration_and_metadata_persisted(client, media_recording, mock_transcriber):
    inspection_id = client.post('/inspections', data={'duration_seconds': '999'}, files={'file': ('video.mp4', media_recording.read_bytes())}).json()['id']
    process_inspection(client.app.state.session_factory.kw['bind'], inspection_id, client.app.state.upload_dir)
    item = client.get(f'/inspections/{inspection_id}').json()
    assert item['status'] == 'completed'
    assert item['duration_seconds'] == pytest.approx(1, abs=0.1)
    assert item['media_metadata']['audio_file_key']
    assert item['media_metadata']['frames']


def test_timeout_and_missing_dependency_are_retryable(media_recording):
    with patch('app.infrastructure.media.ffmpeg.subprocess.run', side_effect=subprocess.TimeoutExpired('ffprobe', 1)):
        with pytest.raises(TimeoutError):
            prepare_recording(media_recording)
    with patch('app.infrastructure.media.ffmpeg.subprocess.run', side_effect=FileNotFoundError):
        with pytest.raises(RuntimeError, match='Не установлен'):
            prepare_recording(media_recording)


def test_partial_artifacts_removed_on_failure(media_recording, tmp_path):
    from app.infrastructure.media import ffmpeg
    uploads = tmp_path / 'uploads'
    uploads.mkdir()
    source = uploads / 'recording'
    source.write_bytes(media_recording.read_bytes())
    original = ffmpeg.run_tool
    def run(args, *pos, **kwargs):
        if 'pcm_s16le' in args:
            raise RuntimeError('Disk failure')
        return original(args, *pos, **kwargs)
    with patch.object(ffmpeg, 'run_tool', side_effect=run):
        with pytest.raises(RuntimeError, match='Disk failure'):
            prepare_recording(source)
    assert list((tmp_path / 'artifacts').iterdir()) == []


def test_frame_sampling_timestamps(tmp_path):
    source = tmp_path / 'sampling.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=64x64:r=2:d=21', '-c:v', 'mpeg4', '-threads', '1', str(source)], check=True, timeout=30)
    frames = prepare_recording(source).metadata['frames']
    assert [frame['requested_timestamp_seconds'] for frame in frames] == [0, 10, 20]


def test_duration_limit_is_permanent(media_recording, monkeypatch):
    monkeypatch.setattr('app.infrastructure.media.ffmpeg.MAX_DURATION_SECONDS', 0.1)
    with pytest.raises(InvalidRecording, match='Длительность'):
        prepare_recording(media_recording)

import json
from pathlib import Path

from app.domain.frame_selection import KeywordFramePolicy
from app.infrastructure.media.adapter import FFmpegMediaPreparer


def word(text, start, end):
    return {'text': text, 'start_seconds': start, 'end_seconds': end}


def test_word_boundaries_and_overlapping_windows():
    policy = KeywordFramePolicy(('люфт', 'щелчок'))
    result = policy.select({'words': [word('ЛЮФТ,', 10, 10.5), word('щелчок', 12, 12.5), word('безлюфтовый', 20, 21)]}, 30)
    assert result.timestamps == [float(i) for i in range(7, 16)]
    assert len(result.events) == 2
    assert result.events[0]['frame_timestamps'] == [float(i) for i in range(7, 14)]


def test_recording_edges_budget_and_missing_words():
    policy = KeywordFramePolicy(('винт',), max_frames=3)
    result = policy.select({'words': [word('винт', 0, 0.5), word('винт', 9, 9.5)]}, 10)
    assert all(0 <= t < 10 for t in result.timestamps)
    assert len(result.timestamps) == 3
    assert result.limited
    assert result.timestamps[-1] == 9
    assert not policy.select({'segments': []}, 10).words_available
    assert policy.select({'words': []}, 10).words_available


def test_extract_keyword_frames_and_manifest(media_recording, tmp_path):
    uploads = tmp_path / 'data' / 'uploads'
    uploads.mkdir(parents=True)
    (uploads / 'video').write_bytes(media_recording.read_bytes())
    media = FFmpegMediaPreparer(uploads)
    prepared = media.prepare('video')
    policy = KeywordFramePolicy(('люфт',), radius_seconds=0)
    # A word spanning the first whole second: reuse the existing overview frame.
    selection = policy.select({'words': [word('люфт', 0, 0.1)]}, prepared.duration_seconds)
    selected = media.select_frames('video', prepared, selection)
    assert selected.metadata['keyword_events'][0]['frame_timestamps'] == [0]
    assert selected.metadata['frame_selection_mode'] == 'keywords_and_overview'
    assert json.loads((uploads.parent / selected.metadata['manifest_file_key']).read_text()) == selected.metadata


def test_additional_frames_are_extracted(media_recording, tmp_path):
    import subprocess
    uploads = tmp_path / 'uploads'
    uploads.mkdir()
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=64x64:r=5:d=4', '-c:v', 'mpeg4', '-threads', '1', str(uploads / 'video.mp4')], check=True, timeout=30)
    media = FFmpegMediaPreparer(uploads)
    prepared = media.prepare('video.mp4')
    plan = KeywordFramePolicy(('люфт',), radius_seconds=1).select({'words': [word('люфт', 2, 2.2)]}, 4)
    selected = media.select_frames('video.mp4', prepared, plan)
    assert [f['requested_timestamp_seconds'] for f in selected.metadata['frames']] == [0, 1, 2, 3]
    assert all((uploads.parent / f['file_key']).is_file() for f in selected.metadata['frames'])


def test_keywords_and_words_are_saved_in_api(client, media_recording, mock_transcriber, monkeypatch):
    from tests.helpers import process_inspection
    transcript = {'text': 'Люфт', 'model': 'test', 'duration_seconds': 1,
                  'segments': [{'start_seconds': 0, 'end_seconds': 1, 'text': 'Люфт'}],
                  'words': [word('Люфт', 0.1, 0.3)]}
    monkeypatch.setattr('app.infrastructure.asr.gigaam.transcribe_audio', lambda _: transcript)
    inspection_id = client.post('/inspections', files={'file': ('video.mp4', media_recording.read_bytes())}).json()['id']
    process_inspection(client.app.state.session_factory.kw['bind'], inspection_id, client.app.state.upload_dir)
    item = client.get('/inspections/' + inspection_id).json()
    assert item['status'] == 'completed'
    assert item['transcription']['words'] == transcript['words']
    event = item['media_metadata']['keyword_events'][0]
    assert event['keyword'] == 'люфт'
    assert event['frame_timestamps'] == [0]
    assert item['media_metadata']['frame_selection_mode'] == 'keywords_and_overview'
    assert item['event_observations'][0]['frame_assessments'][0]['requested_timestamp_seconds'] in event['frame_timestamps']

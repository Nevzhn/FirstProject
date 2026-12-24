import time
import json
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app.bootstrap import build_process_inspection
from app.infrastructure.database.models import Checklist, OutboxMessage
from app.workers.outbox import publish_one
from app.workers.worker import handle_message
from tests.integration.test_followups import setup_question, upload


def test_recording_uses_only_targeted_frames_and_own_message(client, media_recording, monkeypatch):
    parent, engine, base, key = setup_question(client)
    path = f'/inspections/{parent}/recordings'
    result = client.post(f'{base}/{key}/answers', files={'file': ('answer.mp4', media_recording.read_bytes())})
    assert result.status_code == 202
    material = result.json()['material_id']
    assert [row['id'] for row in client.get('/inspections').json()] == [parent]
    assert client.get(f'/inspections/{material}').status_code == 404
    assert [r['kind'] for r in client.get(path).json()] == ['original', 'additional']
    assert client.get(f'/inspections/{uuid4()}/recordings/{material}').status_code == 404
    assert client.get(f'{path}/{material}').json()['status'] == 'pending'
    factory = client.app.state.session_factory
    channel = Mock()
    assert publish_one(factory, channel)
    assert publish_one(factory, channel)
    body = channel.basic_publish.call_args.kwargs['body']
    assert json.loads(body) == {'type': 'recording', 'inspection_id': parent, 'recording_id': material}
    unused = Mock(side_effect=AssertionError('Primary analysis called for a video answer'))
    monkeypatch.setattr('app.application.processing.AnalyzeRecording.__call__', unused)
    monkeypatch.setattr('app.application.checklist.BuildChecklist.__call__', unused)
    vision = Mock(return_value={'status': 'visible', 'evidence': 'Виден объект', 'model': 'test'})
    monkeypatch.setattr('app.infrastructure.vision.qwen.evaluate_frame', vision)
    monkeypatch.setattr('app.infrastructure.vision.followup_decision.QwenFollowupDecisionMaker.decide',
                        lambda self, facts: {'action': 'request_human_review', 'reason': 'Цель видна'})
    process = build_process_inspection(engine, client.app.state.upload_dir)
    handle_message(process, channel, Mock(), Mock(), body, time)
    process(material)  # Legacy delivery of the same UUID must be safe.
    channel.basic_ack.assert_called_once()
    unused.assert_not_called()
    assert vision.call_count == 8
    row = client.get(f'{path}/{material}').json()
    assert result.json()['recording_url'] == f'{path}/{material}'
    assert row['question_id'] == key
    assert row['status'] == 'completed'
    meta = row['media_metadata']
    assert meta['frame_selection_mode'] == 'uniform_answer'
    assert meta['audio_file_key'] is None
    assert [f['requested_timestamp_seconds'] for f in meta['frames']] == [i / 8 for i in range(8)]
    assert client.get(base).json()[0]['status'] == 'needs_review'
    with factory() as session:
        assert session.get(Checklist, material) is None


def test_invalid_answer_fails_independently(client):
    parent, engine, base, question = setup_question(client)
    material = upload(client, base, question)
    process = build_process_inspection(engine, client.app.state.upload_dir)
    process(parent, material)
    assert client.get(f'/inspections/{parent}/recordings/{material}').json()['status'] == 'failed'
    assert client.get(f'/inspections/{parent}').json()['status'] == 'completed'
    assert client.get(base).json()[0]['status'] == 'failed'
    assert upload(client, base, question) != material


def test_populated_upgrade_and_downgrade(database_url, client):
    parent, engine, base, question = setup_question(client)
    material = upload(client, base, question)
    config = Config(str(Path(__file__).resolve().parents[2] / 'backend/alembic.ini'))
    config.attributes['database_url'] = database_url
    command.downgrade(config, '0009')
    with engine.begin() as conn:
        assert conn.scalar(text('SELECT count(*) FROM inspections')) == 2
        conn.execute(text("UPDATE inspections SET transcription=json_build_object('text','test') WHERE id=:id"),
                     {'id': material})
        conn.execute(text("INSERT INTO checklists(inspection_id,text) VALUES (:id,'old')"), {'id': material})
    command.upgrade(config, 'head')
    assert [i['id'] for i in client.get('/inspections').json()] == [parent]
    assert client.get(base).json()[0]['latest_material_id'] == material
    assert client.get(f'/inspections/{parent}/recordings/{material}').json()['original_filename'] == 'new.mp4'
    with client.app.state.session_factory() as session:
        msg = session.scalar(select(OutboxMessage).where(OutboxMessage.recording_id == material))
        assert msg.inspection_id == parent
    command.downgrade(config, '0009')
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT transcription->>'text' FROM inspections WHERE id=:id"), {'id': material}) == 'test'
        assert conn.scalar(text('SELECT text FROM checklists WHERE inspection_id=:id'), {'id': material}) == 'old'
    command.upgrade(config, 'head')


def test_silent_video_answer_and_retry_keep_same_material(client, media_recording, monkeypatch):
    import subprocess
    from app.infrastructure.media.adapter import FFmpegMediaPreparer
    from app.infrastructure.vision.followup_decision import QwenFollowupDecisionMaker
    silent = media_recording.with_name('silent.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(media_recording), '-an', '-c:v', 'copy', str(silent)],
                   check=True, timeout=15)
    parent, engine, base, key = setup_question(client)
    result = client.post(f'{base}/{key}/answers', files={'file': ('silent.mp4', silent.read_bytes())}).json()
    material = result['material_id']
    prepare = FFmpegMediaPreparer(client.app.state.upload_dir).prepare_answer
    attempts = Mock(side_effect=[TimeoutError('temporary'), prepare(material)])
    monkeypatch.setattr(FFmpegMediaPreparer, 'prepare_answer', attempts)
    monkeypatch.setattr('app.infrastructure.vision.qwen.evaluate_frame',
                        lambda path, event: {'status': 'uncertain', 'model': 'test', 'evidence': 'Не видно'})
    decision = Mock(side_effect=[TimeoutError('temporary'), {'action': 'request_more_material', 'reason': 'Темно'}])
    monkeypatch.setattr(QwenFollowupDecisionMaker, 'decide', decision)
    process = build_process_inspection(engine, client.app.state.upload_dir)
    for _ in range(3):
        process(parent, material)
    assert attempts.call_count == 2
    assert decision.call_count == 2
    assert client.get(base).json()[0]['attempt'] == 1
    meta = client.get(result['recording_url']).json()['media_metadata']
    assert meta['has_audio'] is False
    assert len(meta['frames']) == 8
    with client.app.state.session_factory() as session:
        messages = session.scalars(select(OutboxMessage).where(OutboxMessage.recording_id == material)).all()
        assert len(messages) == 3
        assert all(m.inspection_id == parent for m in messages)

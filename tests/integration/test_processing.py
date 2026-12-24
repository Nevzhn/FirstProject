import os
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.infrastructure.database.models import Inspection, InspectionStatus, OutboxMessage
from app.workers.outbox import publish_one
from tests.helpers import process_inspection
from app.domain.errors import InspectionBusy
from app.domain.inspection import ProcessingResult


def upload(client):
    return client.post('/inspections', files={'file': ('test.mp4', b'test recording')}).json()['id']


def test_outbox_transaction_and_broker_failure(client):
    inspection_id = upload(client)
    factory = client.app.state.session_factory
    with factory() as session:
        message = session.scalar(select(OutboxMessage))
        assert message.inspection_id == inspection_id
        assert message.published_at is None
    channel = Mock()
    channel.basic_publish.side_effect = RuntimeError('Broker down')
    with pytest.raises(RuntimeError):
        publish_one(factory, channel)
    with factory() as session:
        assert session.scalar(select(OutboxMessage)).published_at is None
    channel.basic_publish.side_effect = None
    assert publish_one(factory, channel)
    assert not publish_one(factory, channel)


def test_processing_and_duplicate_delivery(client):
    inspection_id = upload(client)
    factory = client.app.state.session_factory
    engine = factory.kw['bind']
    analyzer = Mock(return_value=ProcessingResult('Test checklist'))
    def analyze(path):
        with factory() as session:
            assert session.get(Inspection, inspection_id).status == InspectionStatus.PROCESSING
        return analyzer(path)
    for _ in range(2):
        process_inspection(engine, inspection_id, client.app.state.upload_dir, analyzer=analyze)
    analyzer.assert_called_once()
    assert client.get(f'/inspections/{inspection_id}/checklist').json()['text'] == 'Test checklist'
    with factory() as session:
        assert session.get(Inspection, inspection_id).attempts == 1


def test_bounded_retries_and_failure_queue(client):
    inspection_id = upload(client)
    factory = client.app.state.session_factory
    analyzer = Mock(side_effect=RuntimeError('Temporary failure'))
    for _ in range(4):
        process_inspection(factory.kw['bind'], inspection_id, client.app.state.upload_dir, analyzer=analyzer)
    assert analyzer.call_count == 3
    with factory() as session:
        inspection = session.get(Inspection, inspection_id)
        assert inspection.status == InspectionStatus.FAILED
        assert inspection.error == 'Temporary failure'
        messages = session.scalars(select(OutboxMessage)).all()
        assert len(messages) == 4  # initial task, two retries, one final failure
        assert sum(m.destination == 'inspections.failed' for m in messages) == 1


def test_parallel_processing_is_blocked(client):
    from sqlalchemy import text
    inspection_id = upload(client)
    engine = client.app.state.session_factory.kw['bind']
    with engine.connect() as connection:
        connection.execute(text('SELECT pg_advisory_lock(hashtextextended(:id, 0))'), {'id': inspection_id})
        connection.commit()
        try:
            with pytest.raises(InspectionBusy):
                process_inspection(engine, inspection_id, client.app.state.upload_dir)
        finally:
            connection.execute(text('SELECT pg_advisory_unlock(hashtextextended(:id, 0))'), {'id': inspection_id})
            connection.commit()


def test_real_rabbitmq_roundtrip(client, monkeypatch, media_recording, mock_transcriber):
    from uuid import uuid4
    from app.infrastructure.messaging import rabbitmq
    from app.workers import worker
    from app.bootstrap import build_process_inspection

    url = os.getenv('TEST_RABBITMQ_URL')
    if not url:
        pytest.skip('Set TEST_RABBITMQ_URL to run real broker integration test')
    queue = 'test.' + uuid4().hex
    monkeypatch.setattr(rabbitmq, 'WORK_QUEUE', queue)
    monkeypatch.setattr(rabbitmq, 'FAILED_QUEUE', queue + '.failed')
    monkeypatch.setattr(worker, 'FAILED_QUEUE', queue + '.failed')
    inspection_id = client.post('/inspections', files={'file': ('test.mp4', media_recording.read_bytes())}).json()['id']
    factory = client.app.state.session_factory
    with factory.begin() as session:
        session.scalar(select(OutboxMessage)).destination = queue
    with rabbitmq.open_channel(url) as (connection, channel):
        try:
            assert publish_one(factory, channel)
            method, properties, body = channel.basic_get(queue, auto_ack=False)
            assert method is not None
            worker.handle_message(build_process_inspection(factory.kw['bind'], client.app.state.upload_dir), channel, method, properties, body, connection)
            assert client.get(f'/inspections/{inspection_id}').json()['status'] == 'completed'
            assert client.get(f'/inspections/{inspection_id}/checklist').json()['data']['mode'] == 'missing_profile'
            assert channel.basic_get(queue, auto_ack=False)[0] is None
            # Malformed messages are retained in the failure queue.
            channel.basic_publish(exchange='', routing_key=queue, body=b'bad-json')
            method, properties, body = channel.basic_get(queue, auto_ack=False)
            worker.handle_message(build_process_inspection(factory.kw['bind'], client.app.state.upload_dir), channel, method, properties, body, connection)
            assert channel.basic_get(queue + '.failed', auto_ack=True)[2] == b'bad-json'
        finally:
            channel.queue_delete(queue=queue)
            channel.queue_delete(queue=queue + '.failed')


def test_stages_visible_between_worker_steps(client, media_recording, mock_transcriber, monkeypatch):
    from app.infrastructure.database.repositories import SqlAlchemyInspectionRepository
    from app.infrastructure.retrieval.markdown import load_regulation
    from app.domain.documentation import SearchHit
    from pathlib import Path
    from app.bootstrap import build_process_inspection
    from app.infrastructure.retrieval.qdrant import QdrantDocumentationIndex
    from app.infrastructure.vision.checklist import QwenChecklistWriter

    key = client.post('/inspections', files={'file': ('sample.mp4', media_recording.read_bytes())},
                      data={'documentation_profile': 'DEMO-HINGE-01@1.0'}).json()['id']
    source = load_regulation(Path(__file__).resolve().parents[2] / 'data/documents/DEMO-HINGE-01_v1.md')[0]
    monkeypatch.setattr(QdrantDocumentationIndex, 'search', lambda *args: [SearchHit(source, .8)])
    monkeypatch.setattr(QwenChecklistWriter, 'propose', lambda *args: {
        'status': 'требуется проверка', 'action': 'Проверить', 'reason': 'Тест',
        'model': 'test', 'source_section_id': source.section_id})
    stages = []
    original = SqlAlchemyInspectionRepository.progress

    def observe(repo, row):
        stages.append(client.get('/inspections').json()[0]['processing_stage'])
        original(repo, row)

    monkeypatch.setattr(SqlAlchemyInspectionRepository, 'progress', observe)
    build_process_inspection(client.app.state.session_factory.kw['bind'], client.app.state.upload_dir)(key)
    short, = client.get('/inspections').json()
    assert stages == ['extracting_media', 'transcribing', 'selecting_frames', 'analyzing_frames',
                      'analyzing_frames', 'retrieving_documents']
    assert short['processing_stage'] == 'completed'
    assert short['processed_frames'] == short['total_frames'] == 1
    assert 'transcription' not in short and 'media_metadata' not in short
    assert client.get(f'/inspections/{key}').json()['transcription']['text'] == 'Тест'

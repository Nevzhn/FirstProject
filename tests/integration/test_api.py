from pathlib import Path

from alembic import command
from alembic.config import Config
from uuid import uuid4

from sqlalchemy import create_engine

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.infrastructure.database.models import Checklist, Inspection, InspectionStatus



def upload(client, **data):
    return client.post('/inspections', files={'file': ('recording.mp4', b'example recording')}, data=data)


def test_upload_persist_and_read(client):
    response = upload(client, performed_at='2026-12-13T12:00:00+03:00', duration_seconds='12.5')
    assert response.status_code == 202
    item = response.json()
    assert item['status'] == 'pending'
    assert item['prosthesis_model'] is None
    assert item['performed_at'] == '2026-12-13T09:00:00Z'
    assert 'file_key' not in item
    assert client.get(response.headers['location']).json() == item
    short, = client.get('/inspections').json()
    assert short == {k: item[k] for k in ('id', 'created_at', 'original_filename', 'duration_seconds',
        'workflow_status', 'progress', 'requires_your_response', 'status', 'processing_stage',
        'processed_frames', 'total_frames')}
    assert short['processing_stage'] == 'queued'
    assert client.get('/inspections?offset=1').json() == []
    assert client.get(f"/inspections/{item['id']}/checklist").status_code == 409
    assert (client.app.state.upload_dir / item['id']).read_bytes() == b'example recording'


def test_checklist_response(client):
    inspection_id = upload(client).json()['id']
    with client.app.state.session_factory() as session:
        inspection = session.get(Inspection, inspection_id)
        inspection.status = InspectionStatus.COMPLETED
        inspection.prosthesis_model = 'Test model'
        session.add(Checklist(inspection_id=inspection_id, text='Проверить крепление'))
        session.commit()
    response = client.get(f'/inspections/{inspection_id}/checklist')
    assert response.status_code == 200
    assert response.json()['text'] == 'Проверить крепление'
    assert response.json()['inspection']['prosthesis_model'] == 'Test model'


@pytest.mark.parametrize('data', [
    {'duration_seconds': '-1'},
    {'duration_seconds': 'nan'},
    {'performed_at': '2026-12-13T12:00:00'},
    {'performed_at': 'bad-date'},
])
def test_invalid_metadata(client, data):
    assert upload(client, **data).status_code == 422
    assert client.get('/inspections').json() == []
    assert list(client.app.state.upload_dir.iterdir()) == []


def test_missing_and_invalid_ids(client):
    assert client.get('/inspections/not-a-uuid').status_code == 422
    assert client.get(f'/inspections/{uuid4()}').status_code == 404
    assert client.get(f'/inspections/{uuid4()}/checklist').status_code == 404
    assert client.get('/inspections?limit=0').status_code == 422
    assert client.post('/inspections').status_code == 422


def test_empty_and_oversized_files_are_removed(client):
    assert client.post('/inspections', files={'file': ('empty.mp4', b'')}).status_code == 422
    client.app.state.max_upload_bytes = 3
    assert upload(client).status_code == 413
    assert client.get('/inspections').json() == []
    assert list(client.app.state.upload_dir.iterdir()) == []


def test_data_survives_application_restart(tmp_path, database_url):
    with TestClient(create_app(tmp_path, database_url)) as client:
        inspection_id = upload(client).json()['id']
    with TestClient(create_app(tmp_path, database_url)) as client:
        assert client.get(f'/inspections/{inspection_id}').status_code == 200



def test_migration_roundtrip(database_url):
    from sqlalchemy import inspect

    config = Config(str(Path(__file__).resolve().parents[2] / 'backend/alembic.ini'))
    config.attributes['database_url'] = database_url
    command.check(config)
    command.downgrade(config, 'base')
    engine = create_engine(database_url)
    try:
        assert 'inspections' not in inspect(engine).get_table_names()
        command.upgrade(config, 'head')
        assert {'inspections', 'checklists'} <= set(inspect(engine).get_table_names())
        command.check(config)
    finally:
        engine.dispose()


def test_scoped_recording_playback(client):
    key = upload(client).json()['id']
    url = f'/inspections/{key}/recordings/{key}/content'
    response = client.get(url, headers={'Range': 'bytes=0-6'})
    assert response.status_code == 206 and response.content == b'example'
    assert client.get(f'/inspections/{uuid4()}/recordings/{key}/content').status_code == 404

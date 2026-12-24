import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.main import create_app


@pytest.fixture
def database_url():
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Set TEST_DATABASE_URL to run PostgreSQL integration tests')
    schema = 'test_' + uuid4().hex
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated_url = make_url(url).update_query_dict({'options': f'-csearch_path={schema}'}).render_as_string(hide_password=False)
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / 'backend/alembic.ini'))
        config.attributes['database_url'] = isolated_url
        command.upgrade(config, 'head')
        yield isolated_url
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.fixture
def client(tmp_path, database_url):
    with TestClient(create_app(tmp_path, database_url)) as client:
        yield client




@pytest.fixture
def media_recording(tmp_path):
    import shutil
    import subprocess
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('FFmpeg and ffprobe are required')
    path = tmp_path / 'fixture.mp4'
    subprocess.run([
        'ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=blue:s=64x64:r=10:d=1',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-c:v', 'mpeg4', '-threads', '1',
        '-c:a', 'aac', '-shortest', str(path),
    ], check=True, timeout=30)
    return path


@pytest.fixture
def mock_transcriber(monkeypatch):
    monkeypatch.setattr("app.infrastructure.vision.qwen.evaluate_frame", lambda path, event: {
        "status": "uncertain", "evidence": "Тестовая проверка", "model": "test-vision"})
    monkeypatch.setattr("app.infrastructure.vision.qwen.describe_frame", lambda _: {"description": "Тестовый кадр", "model": "test-vision"})
    # Media/broker tests do not require the user's remote GPU server.
    monkeypatch.setattr('app.infrastructure.asr.gigaam.transcribe_audio', lambda _: {
        'text': 'Тест', 'model': 'test', 'duration_seconds': 1,
        'segments': [{'start_seconds': 0, 'end_seconds': 1, 'text': 'Тест'}],
    })

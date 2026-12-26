import pika
from sqlalchemy.engine import make_url

from app.core.config import get_database_url, get_rabbitmq_url


def test_service_credentials_survive_url_parsing(monkeypatch):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.delenv('RABBITMQ_URL', raising=False)
    user = 'test@user'
    password = ':/?#[]@%+ $'
    monkeypatch.setenv('POSTGRES_HOST', 'postgres')
    monkeypatch.setenv('POSTGRES_PORT', '5432')
    monkeypatch.setenv('POSTGRES_DB', 'test_db')
    monkeypatch.setenv('POSTGRES_USER', user)
    monkeypatch.setenv('POSTGRES_PASSWORD', password)
    monkeypatch.setenv('RABBITMQ_HOST', 'rabbitmq')
    monkeypatch.setenv('RABBITMQ_PORT', '5672')
    monkeypatch.setenv('RABBITMQ_DEFAULT_USER', user)
    monkeypatch.setenv('RABBITMQ_DEFAULT_PASS', password)

    db = make_url(get_database_url())
    assert (db.host, db.port, db.database) == ('postgres', 5432, 'test_db')
    assert (db.username, db.password) == (user, password)

    broker = pika.URLParameters(get_rabbitmq_url())
    assert (broker.host, broker.port, broker.virtual_host) == ('rabbitmq', 5672, '/')
    assert (broker.credentials.username, broker.credentials.password) == (user, password)


def test_explicit_connection_urls_take_priority(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg://localhost/test')
    monkeypatch.setenv('RABBITMQ_URL', 'amqp://localhost/test')
    assert get_database_url() == 'postgresql+psycopg://localhost/test'
    assert get_rabbitmq_url() == 'amqp://localhost/test'

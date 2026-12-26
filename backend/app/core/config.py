import os
from pathlib import Path
from urllib.parse import quote

from sqlalchemy.engine import URL


def get_database_url() -> str:
    if url := os.getenv('DATABASE_URL'):
        return url
    return URL.create(
        'postgresql+psycopg',
        username=os.getenv('POSTGRES_USER'),
        password=os.getenv('POSTGRES_PASSWORD'),
        host=os.getenv('POSTGRES_HOST', 'localhost'),
        port=int(os.getenv('POSTGRES_PORT', '55432')),
        database=os.getenv('POSTGRES_DB', 'inspections'),
    ).render_as_string(hide_password=False)


def get_data_dir() -> Path:
    return Path(os.getenv("DATA_DIR", "data"))


MAX_UPLOAD_BYTES = 500 * 1024 * 1024


def get_rabbitmq_url() -> str:
    if url := os.getenv('RABBITMQ_URL'):
        return url
    user = quote(os.environ['RABBITMQ_DEFAULT_USER'], safe='')
    password = quote(os.environ['RABBITMQ_DEFAULT_PASS'], safe='')
    host = os.getenv('RABBITMQ_HOST', 'localhost')
    port = os.getenv('RABBITMQ_PORT', '56730')
    return f'amqp://{user}:{password}@{host}:{port}/%2F'


def get_gigaam_url() -> str | None:
    return os.getenv('GIGAAM_URL') or None


def get_gigaam_timeout() -> float:
    return float(os.getenv('GIGAAM_TIMEOUT_SECONDS', '1800'))


def get_qwen_url() -> str | None:
    return os.getenv('QWEN_URL') or None


def get_qwen_model() -> str:
    return os.getenv('QWEN_MODEL', 'qwen-vl')


def get_qwen_timeout() -> float:
    return float(os.getenv('QWEN_TIMEOUT_SECONDS', '180'))



def get_frame_keywords() -> tuple[str, ...]:
    defaults = 'люфт,люфта,щелчок,щелчки,крепление,крепления,винт,винты,трещина,трещины,логотип,клавиатура,клавиатуру'
    return tuple(word.strip() for word in os.getenv('FRAME_KEYWORDS', defaults).split(',') if word.strip())


def get_frame_window_seconds() -> int:
    return int(os.getenv('FRAME_WINDOW_SECONDS', '3'))


def get_frame_budget() -> int:
    return int(os.getenv('FRAME_MAX_COUNT', '120'))



def get_qwen_token_budgets() -> tuple[int, int]:
    initial = int(os.getenv('QWEN_MAX_TOKENS', '512'))
    retry = int(os.getenv('QWEN_RETRY_MAX_TOKENS', '1024'))
    if not 64 <= initial <= retry <= 2048:
        raise ValueError('Ожидается 64 <= QWEN_MAX_TOKENS <= QWEN_RETRY_MAX_TOKENS <= 2048')
    return initial, retry


def get_qdrant_url() -> str:
    return os.getenv('QDRANT_URL', 'http://localhost:6335')


def get_document_collection() -> str:
    return os.getenv('DOCUMENT_COLLECTION', 'demo_regulations_e5_small_v1')


def get_embedding_cache() -> str:
    return os.getenv('EMBEDDING_CACHE_DIR', str(get_data_dir() / 'embedding-cache'))

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def make_database(url: str):
    config = make_url(url)
    if config.drivername != 'postgresql+psycopg':
        raise ValueError('DATABASE_URL must use postgresql+psycopg://')
    # Keep API timestamps consistent across hosts without dropping the test search_path.
    options = config.query.get('options', '')
    config = config.update_query_dict({'options': f'{options} -c timezone=UTC'.strip()})
    engine = create_engine(config, pool_pre_ping=True)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)

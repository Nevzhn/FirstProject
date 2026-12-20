from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def make_database(url: str):
    if make_url(url).drivername != 'postgresql+psycopg':
        raise ValueError('DATABASE_URL must use postgresql+psycopg://')
    engine = create_engine(url, pool_pre_ping=True)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)

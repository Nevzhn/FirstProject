from alembic import context

from app.core.config import get_database_url
from app.infrastructure.database.connection import make_database
from app.infrastructure.database.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations(connection):
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=config.attributes.get('database_url') or get_database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    connection = config.attributes.get('connection')
    if connection is not None:
        run_migrations(connection)
    else:
        engine, _ = make_database(config.attributes.get('database_url') or get_database_url())
        try:
            with engine.connect() as connection:
                run_migrations(connection)
        finally:
            engine.dispose()

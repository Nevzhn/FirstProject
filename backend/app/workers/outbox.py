"""Run with: python -m app.workers.outbox"""
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import get_database_url
from app.infrastructure.database.connection import make_database
from app.infrastructure.database.models import OutboxMessage
from app.infrastructure.messaging.rabbitmq import open_channel, publish

log = logging.getLogger(__name__)


def publish_one(session_factory, channel) -> bool:
    with session_factory.begin() as session:
        message = session.scalar(
            select(OutboxMessage).where(OutboxMessage.published_at.is_(None))
            .order_by(OutboxMessage.created_at).with_for_update(skip_locked=True).limit(1)
        )
        if message is None:
            return False
        publish(channel, message.destination, message.inspection_id, message.id, message.recording_id)
        # Only mark sent after broker confirmation; a crash here can cause a duplicate.
        message.published_at = datetime.now(timezone.utc)
        log.info('Published inspection=%s queue=%s', message.inspection_id, message.destination)
    return True


def main():
    logging.basicConfig(level=logging.INFO)
    engine, session_factory = make_database(get_database_url())
    try:
        while True:
            try:
                with open_channel() as (connection, channel):
                    while True:
                        if not publish_one(session_factory, channel):
                            connection.sleep(1)
            except Exception:
                log.exception('Outbox publication failed; reconnecting in 5 seconds')
                time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()

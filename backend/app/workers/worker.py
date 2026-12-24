"""Run with: python -m app.workers.worker"""
import json
import logging
import time

import pika
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from app.core.config import get_database_url, get_data_dir
from app.infrastructure.database.connection import make_database
from app.infrastructure.messaging.rabbitmq import WORK_QUEUE, FAILED_QUEUE, open_channel
from app.bootstrap import build_process_inspection
from app.domain.errors import UnknownInspection

log = logging.getLogger(__name__)


def handle_message(process_inspection, channel, method, properties, body, connection):
    try:
        payload = json.loads(body)
        inspection_id = str(UUID(str(payload['inspection_id'])))
        kind = payload.get('type', 'inspection')
        if kind not in ('inspection', 'recording') or (kind == 'recording') != ('recording_id' in payload):
            raise ValueError('Несогласованный тип задания')
        args = (inspection_id, str(UUID(str(payload['recording_id'])))) if kind == 'recording' else (inspection_id,)
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        # Preserve malformed payload for investigation before acknowledging it.
        channel.basic_publish(exchange='', routing_key=FAILED_QUEUE, body=body, properties=pika.BasicProperties(delivery_mode=2, content_type=properties.content_type, message_id=properties.message_id), mandatory=True)
        channel.basic_ack(method.delivery_tag)
        return
    # Keep RabbitMQ heartbeats running while processing in another thread.
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(process_inspection, *args)
        while not future.done():
            connection.sleep(0.1)
        try:
            future.result()  # Infrastructure errors leave the message unacknowledged.
        except UnknownInspection:
            channel.basic_publish(exchange='', routing_key=FAILED_QUEUE, body=body, properties=pika.BasicProperties(delivery_mode=2, content_type=properties.content_type, message_id=properties.message_id), mandatory=True)
    channel.basic_ack(method.delivery_tag)
    log.info('Handled inspection=%s', inspection_id)


def main():
    logging.basicConfig(level=logging.INFO)
    engine, _ = make_database(get_database_url())
    process_inspection = build_process_inspection(engine, get_data_dir().resolve() / "uploads")
    try:
        while True:
            try:
                with open_channel() as (connection, channel):
                    log.info('Worker ready: queue=%s', WORK_QUEUE)
                    while True:
                        method, properties, body = channel.basic_get(WORK_QUEUE, auto_ack=False)
                        if method is None:
                            connection.sleep(1)
                            continue
                        handle_message(process_inspection, channel, method, properties, body, connection)
            except Exception:
                log.exception('Processing interrupted; message will be requeued')
                time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()

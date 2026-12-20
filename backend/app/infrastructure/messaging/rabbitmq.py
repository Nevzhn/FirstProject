import json
from contextlib import contextmanager

import pika

from app.core.config import get_rabbitmq_url

WORK_QUEUE = 'inspections'
FAILED_QUEUE = 'inspections.failed'


@contextmanager
def open_channel(url: str | None = None):
    parameters = pika.URLParameters(url or get_rabbitmq_url())
    parameters.heartbeat = 60
    parameters.blocked_connection_timeout = 30
    parameters.socket_timeout = 10
    connection = pika.BlockingConnection(parameters)
    try:
        channel = connection.channel()
        for queue in (WORK_QUEUE, FAILED_QUEUE):
            channel.queue_declare(queue=queue, durable=True)
        channel.confirm_delivery()
        channel.basic_qos(prefetch_count=1)
        yield connection, channel
    finally:
        if connection.is_open:
            connection.close()


def publish(channel, destination: str, inspection_id: str, message_id: str, recording_id=None):
    payload = {'type': 'recording' if recording_id else 'inspection', 'inspection_id': inspection_id}
    if recording_id:
        payload['recording_id'] = recording_id
    channel.basic_publish(
        exchange='', routing_key=destination,
        body=json.dumps(payload).encode(),
        mandatory=True,
        properties=pika.BasicProperties(
            delivery_mode=2, content_type='application/json', message_id=message_id,
        ),
    )

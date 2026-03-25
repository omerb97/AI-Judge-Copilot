"""Azure Queue Storage utilities shared across services."""

import json
import os
import base64
from azure.storage.queue import QueueClient
from pydantic import BaseModel


TRANSCRIPTION_QUEUE = "transcription-queue"
JUDGING_QUEUE = "judging-queue"
CHAIR_QUEUE = "chair-queue"


def get_queue_client(queue_name: str) -> QueueClient:
    connection_string = os.environ["AZURE_STORAGE_CONNECTION_STRING"]
    client = QueueClient.from_connection_string(connection_string, queue_name)
    try:
        client.create_queue()
    except Exception:
        pass  # Queue already exists
    return client


def send_message(queue_name: str, message: BaseModel | dict):
    client = get_queue_client(queue_name)
    if isinstance(message, BaseModel):
        message_body = message.model_dump_json()
    else:
        message_body = json.dumps(message, default=str)
    # Azure Queue Storage expects base64-encoded messages
    encoded = base64.b64encode(message_body.encode("utf-8")).decode("utf-8")
    client.send_message(encoded)


def receive_messages(queue_name: str, max_messages: int = 1, visibility_timeout: int = 300):
    """Receive messages from a queue. Returns list of (message_id, pop_receipt, decoded_body)."""
    client = get_queue_client(queue_name)
    messages = client.receive_messages(max_messages=max_messages, visibility_timeout=visibility_timeout)
    results = []
    for msg in messages:
        try:
            decoded = base64.b64decode(msg.content).decode("utf-8")
            body = json.loads(decoded)
        except Exception:
            body = msg.content
        results.append({
            "message_id": msg.id,
            "pop_receipt": msg.pop_receipt,
            "body": body,
        })
    return results


def delete_message(queue_name: str, message_id: str, pop_receipt: str):
    client = get_queue_client(queue_name)
    client.delete_message(message_id, pop_receipt)

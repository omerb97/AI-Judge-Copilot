"""Azure Blob Storage utilities shared across services."""

import json
import os
from datetime import datetime
from azure.storage.blob import BlobServiceClient
from .models import DebateMetadata


def get_blob_service_client() -> BlobServiceClient:
    connection_string = os.environ["AZURE_STORAGE_CONNECTION_STRING"]
    return BlobServiceClient.from_connection_string(connection_string)


def get_container_client(container_name: str = "debates"):
    client = get_blob_service_client()
    container = client.get_container_client(container_name)
    if not container.exists():
        container.create_container()
    return container


def upload_blob(container_name: str, blob_path: str, data: bytes | str, content_type: str = "application/octet-stream"):
    container = get_container_client(container_name)
    blob_client = container.get_blob_client(blob_path)
    if isinstance(data, str):
        data = data.encode("utf-8")
        content_type = "text/plain"
    blob_client.upload_blob(data, overwrite=True, content_settings={"content_type": content_type})
    return blob_client.url


def download_blob(container_name: str, blob_path: str) -> bytes:
    container = get_container_client(container_name)
    blob_client = container.get_blob_client(blob_path)
    return blob_client.download_blob().readall()


def download_blob_text(container_name: str, blob_path: str) -> str:
    return download_blob(container_name, blob_path).decode("utf-8")


def upload_json(container_name: str, blob_path: str, data: dict):
    json_str = json.dumps(data, indent=2, default=str)
    upload_blob(container_name, blob_path, json_str, content_type="application/json")


def download_json(container_name: str, blob_path: str) -> dict:
    text = download_blob_text(container_name, blob_path)
    return json.loads(text)


def save_metadata(debate_id: str, metadata: DebateMetadata):
    metadata.updated_at = datetime.utcnow()
    upload_json("debates", f"{debate_id}/metadata.json", metadata.model_dump())


def load_metadata(debate_id: str) -> DebateMetadata:
    data = download_json("debates", f"{debate_id}/metadata.json")
    return DebateMetadata(**data)


def blob_exists(container_name: str, blob_path: str) -> bool:
    container = get_container_client(container_name)
    blob_client = container.get_blob_client(blob_path)
    return blob_client.exists()

"""Rules Service — serves BP debate rules to other services."""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .config import settings

app = FastAPI(
    title="BP Debate Rules Service",
    description="Serves British Parliamentary debate rules for AI judges",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_rules_cache: str | None = None


def _load_rules() -> str:
    """Load rules from local file or Azure Blob Storage."""
    global _rules_cache
    if _rules_cache is not None:
        return _rules_cache

    if settings.use_local_rules:
        try:
            with open(settings.local_rules_path, "r", encoding="utf-8") as f:
                _rules_cache = f.read()
        except FileNotFoundError:
            raise HTTPException(status_code=500, detail="Rules file not found locally")
    else:
        try:
            from azure.storage.blob import BlobServiceClient
            blob_service = BlobServiceClient.from_connection_string(
                settings.azure_storage_connection_string
            )
            blob_client = blob_service.get_blob_client(
                container=settings.rules_container_name,
                blob=settings.rules_blob_path,
            )
            _rules_cache = blob_client.download_blob().readall().decode("utf-8")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to load rules from blob: {e}")

    return _rules_cache


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "rules-service"}


@app.get("/rules")
async def get_rules():
    """Return the full BP debate rules document."""
    rules_text = _load_rules()
    return {
        "rules": rules_text,
        "format": "markdown",
        "source": "local" if settings.use_local_rules else "blob",
    }


@app.get("/rules/text")
async def get_rules_text():
    """Return rules as plain text (for direct inclusion in prompts)."""
    return _load_rules()


@app.post("/rules/reload")
async def reload_rules():
    """Force reload of rules (clears cache)."""
    global _rules_cache
    _rules_cache = None
    _load_rules()
    return {"status": "reloaded"}

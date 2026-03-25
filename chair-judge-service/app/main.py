"""Chair Judge service — polls chair-queue and aggregates panel judge results."""

import asyncio
import json
import logging
import os
import re
import sys
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from openai import AsyncAzureOpenAI

# ---------------------------------------------------------------------------
# Shared module path setup
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from shared.blob_utils import (  # noqa: E402
    download_json,
    upload_json,
)
from shared.models import (  # noqa: E402
    ChairQueueMessage,
    ChairResult,
    DebateMetadata,
    DebateStatus,
    Team,
    TEAM_DISPLAY_NAMES,
)
from shared.queue_utils import (  # noqa: E402
    CHAIR_QUEUE,
    delete_message,
    receive_messages,
)

from app.config import settings  # noqa: E402
from app.prompts import build_chair_prompt  # noqa: E402

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("chair-judge-service")

# ---------------------------------------------------------------------------
# Azure OpenAI client (lazy singleton)
# ---------------------------------------------------------------------------
_openai_client: AsyncAzureOpenAI | None = None


def _get_openai_client() -> AsyncAzureOpenAI:
    global _openai_client
    if _openai_client is None:
        _openai_client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_ai_endpoint,
            api_key=settings.azure_ai_key,
            api_version="2024-12-01-preview",
        )
    return _openai_client


# ---------------------------------------------------------------------------
# Metadata helpers (with blob-lease based atomic update)
# ---------------------------------------------------------------------------

def _acquire_blob_lease(container_name: str, blob_path: str, lease_duration: int = 30):
    """
    Acquire an exclusive blob lease so that concurrent workers serialise
    metadata updates.  Returns the lease object (use ``lease.id`` when
    writing, and ``lease.release()`` when done).

    ``lease_duration`` must be between 15–60 seconds (Azure constraint).
    """
    from azure.storage.blob import BlobLeaseClient
    from shared.blob_utils import get_container_client

    container = get_container_client(container_name)
    blob_client = container.get_blob_client(blob_path)
    lease = BlobLeaseClient(blob_client)
    lease.acquire(lease_duration=lease_duration)
    return lease, blob_client


def _update_metadata_to_completed(debate_id: str) -> None:
    """
    Atomically update the debate metadata status to ``completed``.

    Uses an Azure blob lease to ensure safe concurrent access.
    """
    blob_path = f"{debate_id}/metadata.json"
    lease, blob_client = _acquire_blob_lease(settings.debates_container, blob_path)

    try:
        # Read under lease
        raw = blob_client.download_blob(lease=lease).readall()
        metadata = json.loads(raw.decode("utf-8"))

        metadata["status"] = DebateStatus.COMPLETED.value
        metadata["updated_at"] = datetime.utcnow().isoformat()

        # Write under lease
        blob_client.upload_blob(
            json.dumps(metadata, indent=2, default=str).encode("utf-8"),
            overwrite=True,
            lease=lease,
        )
        logger.info("Metadata for debate %s updated to '%s'", debate_id, DebateStatus.COMPLETED.value)

    finally:
        try:
            lease.release()
        except Exception:
            pass  # lease will auto-expire if release fails


def _update_metadata_to_failed(debate_id: str, error_message: str) -> None:
    """
    Atomically update the debate metadata status to ``failed`` with an
    error message.
    """
    blob_path = f"{debate_id}/metadata.json"
    try:
        lease, blob_client = _acquire_blob_lease(settings.debates_container, blob_path)
    except Exception:
        logger.exception("Could not acquire lease to mark debate %s as failed", debate_id)
        return

    try:
        raw = blob_client.download_blob(lease=lease).readall()
        metadata = json.loads(raw.decode("utf-8"))

        metadata["status"] = DebateStatus.FAILED.value
        metadata["error_message"] = error_message
        metadata["updated_at"] = datetime.utcnow().isoformat()

        blob_client.upload_blob(
            json.dumps(metadata, indent=2, default=str).encode("utf-8"),
            overwrite=True,
            lease=lease,
        )
        logger.info("Metadata for debate %s updated to '%s'", debate_id, DebateStatus.FAILED.value)

    finally:
        try:
            lease.release()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Helper — fetch rules from the rules-service
# ---------------------------------------------------------------------------

async def fetch_rules() -> str:
    """Fetch the full BP rules text from the rules-service."""
    url = f"{settings.rules_service_url}/rules"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()
        # The rules-service returns { "rules": "..." } or the full markdown
        if isinstance(data, dict):
            return data.get("rules", data.get("content", json.dumps(data)))
        return str(data)


# ---------------------------------------------------------------------------
# Helper — download all judge results
# ---------------------------------------------------------------------------

def download_judge_results(debate_id: str, judge_count: int) -> list[dict]:
    """
    Download judge result JSON files from blob storage.

    Expects files at: ``debates/{debate_id}/judgments/judge_{i}.json``
    for i in 1 .. judge_count.
    """
    results: list[dict] = []
    for i in range(1, judge_count + 1):
        blob_path = f"{debate_id}/judgments/judge_{i}.json"
        logger.info("Downloading judge result: %s", blob_path)
        try:
            result = download_json(settings.debates_container, blob_path)
            results.append(result)
        except Exception:
            logger.exception("Failed to download judge result: %s", blob_path)
            raise
    return results


# ---------------------------------------------------------------------------
# Helper — parse the AI response JSON
# ---------------------------------------------------------------------------

def parse_chair_response(raw_text: str) -> dict:
    """
    Extract and parse the JSON object from the model's response.

    The model is instructed to return only JSON, but may wrap it in a
    markdown code fence.  This function handles both cases.
    """
    text = raw_text.strip()

    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    return json.loads(text)


# ---------------------------------------------------------------------------
# Core processing function
# ---------------------------------------------------------------------------

async def process_chair_message(msg: dict) -> None:
    """Process a single chair-queue message end-to-end."""
    body = msg["body"]
    message_id = msg["message_id"]
    pop_receipt = msg["pop_receipt"]

    # Parse the queue message
    queue_msg = ChairQueueMessage(**body)
    debate_id = queue_msg.debate_id
    judge_count = queue_msg.judge_count

    logger.info(
        "Processing chair deliberation — debate=%s, judge_count=%d",
        debate_id,
        judge_count,
    )

    try:
        # 1. Download all judge results from blob storage
        logger.info("Downloading %d judge results for debate %s…", judge_count, debate_id)
        judge_results = download_judge_results(debate_id, judge_count)
        logger.info("Successfully downloaded %d judge results", len(judge_results))

        # 2. Download metadata (for motion + infoslide)
        logger.info("Downloading debate metadata…")
        metadata_dict = download_json(settings.debates_container, f"{debate_id}/metadata.json")
        metadata = DebateMetadata(**metadata_dict)
        motion = metadata.motion
        infoslide = metadata.infoslide
        logger.info("Motion: %s", motion)

        # 3. Fetch rules from the rules-service
        logger.info("Fetching rules from rules-service at %s…", settings.rules_service_url)
        rules_text = await fetch_rules()
        logger.info("Fetched rules (%d characters)", len(rules_text))

        # 4. Build the chair prompt with all judge results
        logger.info("Building chair judge prompt…")
        system_prompt, user_prompt = build_chair_prompt(
            rules_text=rules_text,
            motion=motion,
            infoslide=infoslide,
            judge_results=judge_results,
        )
        logger.info(
            "Prompt built — system: %d chars, user: %d chars",
            len(system_prompt),
            len(user_prompt),
        )

        # 5. Call Azure AI Foundry
        logger.info("Calling Azure AI Foundry (model=%s)…", settings.azure_ai_model)
        client = _get_openai_client()
        response = await client.chat.completions.create(
            model=settings.azure_ai_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,  # Lower temperature for more consistent chair calls
            max_tokens=4096,
        )

        raw_response = response.choices[0].message.content
        logger.info("Received AI response (%d characters)", len(raw_response or ""))

        if not raw_response:
            raise ValueError("Empty response from Azure AI Foundry")

        # 6. Parse the response
        logger.info("Parsing chair response…")
        parsed = parse_chair_response(raw_response)

        # Validate required fields
        final_ranking = parsed.get("final_ranking")
        rationale = parsed.get("rationale")

        if not final_ranking or not rationale:
            raise ValueError(
                f"Parsed response missing required fields. "
                f"Got keys: {list(parsed.keys())}"
            )

        if len(final_ranking) != 4:
            raise ValueError(
                f"Expected 4 teams in final_ranking, got {len(final_ranking)}"
            )

        # Validate that all four teams are present
        ranked_teams = {entry["team"] for entry in final_ranking}
        expected_teams = {t.value for t in Team}
        if ranked_teams != expected_teams:
            raise ValueError(
                f"Final ranking teams {ranked_teams} don't match "
                f"expected teams {expected_teams}"
            )

        logger.info("Chair response parsed successfully")

        # 7. Build the final result object
        chair_result = {
            "final_ranking": final_ranking,
            "rationale": rationale,
            "individual_judge_results": judge_results,
            "timestamp": datetime.utcnow().isoformat(),
        }

        # 8. Save the chair result to blob storage
        result_path = f"{debate_id}/judgments/chair_final.json"
        logger.info("Saving chair result to %s…", result_path)
        upload_json(settings.debates_container, result_path, chair_result)
        logger.info("Chair result saved successfully")

        # 9. Update metadata status to "completed" (atomic)
        _update_metadata_to_completed(debate_id)

        # 10. Delete the queue message (ACK successful processing)
        delete_message(CHAIR_QUEUE, message_id, pop_receipt)
        logger.info(
            "Chair deliberation complete for debate %s — message deleted",
            debate_id,
        )

    except Exception as e:
        logger.exception(
            "Failed to process chair deliberation for debate %s", debate_id
        )
        # Mark the debate as failed so the frontend can display the error
        _update_metadata_to_failed(debate_id, f"Chair deliberation failed: {e}")
        # Don't delete the message — let visibility timeout expire for retry
        raise


# ---------------------------------------------------------------------------
# Background polling loop
# ---------------------------------------------------------------------------

async def poll_chair_queue() -> None:
    """
    Continuously poll the chair queue for new messages.

    On error the message is *not* deleted, so it will become visible again
    after the visibility timeout expires and can be retried.
    """
    logger.info(
        "Starting chair queue poller (interval=%ds)",
        settings.poll_interval_seconds,
    )

    while True:
        try:
            messages = receive_messages(
                CHAIR_QUEUE,
                max_messages=1,
                visibility_timeout=600,  # 10 min — chair deliberation can take time
            )

            if not messages:
                await asyncio.sleep(settings.poll_interval_seconds)
                continue

            for msg in messages:
                try:
                    await process_chair_message(msg)
                except Exception:
                    logger.exception(
                        "Failed to process chair message %s — it will be retried",
                        msg.get("message_id", "unknown"),
                    )
                    # Don't delete — let visibility timeout expire for retry

        except Exception:
            logger.exception(
                "Error polling chair queue — will retry in %ds",
                settings.poll_interval_seconds,
            )
            await asyncio.sleep(settings.poll_interval_seconds)


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(application: FastAPI):
    """Start the background queue poller on startup, cancel it on shutdown."""
    task = asyncio.create_task(poll_chair_queue())
    logger.info("Chair Judge service started on port %d", settings.port)
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        logger.info("Queue poller task cancelled")


app = FastAPI(
    title="AI Judge Copilot — Chair Judge Service",
    description=(
        "Polls the chair-queue, aggregates individual judge assessments, "
        "and produces a final authoritative ranking using Azure AI Foundry."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "chair-judge",
        "version": "0.1.0",
    }


# ---------------------------------------------------------------------------
# Local development entry-point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)

"""Speech-to-Text service — polls transcription-queue and transcribes audio."""

import asyncio
import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# ---------------------------------------------------------------------------
# Shared module path setup
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from shared.blob_utils import (  # noqa: E402
    download_blob,
    download_json,
    load_metadata,
    save_metadata,
    upload_blob,
)
from shared.models import (  # noqa: E402
    DebateStatus,
    JudgingQueueMessage,
    TranscriptionQueueMessage,
)
from shared.queue_utils import (  # noqa: E402
    JUDGING_QUEUE,
    TRANSCRIPTION_QUEUE,
    delete_message,
    receive_messages,
    send_message,
)

from app.config import settings  # noqa: E402
from app.transcriber import transcribe_audio  # noqa: E402

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("speech-to-text-service")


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


def _update_metadata_atomically(debate_id: str) -> bool:
    """
    Atomically increment ``transcripts_completed`` on the debate metadata.

    Uses an Azure blob lease to ensure that even when multiple transcription
    workers finish simultaneously, the counter is always correct.

    Returns ``True`` when this call has transitioned the debate to the
    ``judging`` state (i.e. all transcripts are complete).
    """
    blob_path = f"{debate_id}/metadata.json"
    lease, blob_client = _acquire_blob_lease(settings.debates_container, blob_path)

    try:
        # Read under lease
        raw = blob_client.download_blob(lease=lease).readall()
        metadata = json.loads(raw.decode("utf-8"))

        metadata["transcripts_completed"] = metadata.get("transcripts_completed", 0) + 1
        metadata["status"] = DebateStatus.TRANSCRIBING.value
        metadata["updated_at"] = datetime.utcnow().isoformat()

        all_done = metadata["transcripts_completed"] >= metadata.get(
            "transcripts_total", 8
        )
        if all_done:
            metadata["status"] = DebateStatus.JUDGING.value

        # Write under lease
        blob_client.upload_blob(
            json.dumps(metadata, indent=2, default=str).encode("utf-8"),
            overwrite=True,
            lease=lease,
        )
        return all_done

    finally:
        try:
            lease.release()
        except Exception:
            pass  # lease will auto-expire if release fails


# ---------------------------------------------------------------------------
# Core processing function
# ---------------------------------------------------------------------------

async def process_message(msg: dict) -> None:
    """Process a single transcription queue message end-to-end."""
    body = msg["body"]
    message_id = msg["message_id"]
    pop_receipt = msg["pop_receipt"]

    # Parse the queue message
    queue_msg = TranscriptionQueueMessage(**body)
    debate_id = queue_msg.debate_id
    speaker = queue_msg.speaker
    audio_blob_path = queue_msg.audio_blob_path

    logger.info(
        "Processing transcription — debate=%s speaker=%s blob=%s",
        debate_id,
        speaker,
        audio_blob_path,
    )

    # 1. Download audio from blob storage
    logger.info("Downloading audio from blob: %s", audio_blob_path)
    audio_data = download_blob(settings.debates_container, audio_blob_path)
    logger.info("Downloaded %d bytes of audio data", len(audio_data))

    # 2. Transcribe audio using Azure Speech Service
    logger.info("Starting transcription for speaker %s…", speaker)
    transcript = await transcribe_audio(
        audio_data=audio_data,
        speech_key=settings.azure_speech_key,
        speech_region=settings.azure_speech_region,
    )
    logger.info(
        "Transcription complete for speaker %s — %d characters",
        speaker,
        len(transcript),
    )

    if not transcript.strip():
        logger.warning(
            "Empty transcript produced for debate=%s speaker=%s", debate_id, speaker
        )

    # 3. Upload transcript to blob storage
    transcript_path = f"{debate_id}/transcripts/{speaker}.txt"
    upload_blob(
        container_name=settings.debates_container,
        blob_path=transcript_path,
        data=transcript,
        content_type="text/plain",
    )
    logger.info("Uploaded transcript to %s", transcript_path)

    # 4. Update metadata atomically (handles concurrent updates safely)
    all_done = _update_metadata_atomically(debate_id)

    if all_done:
        logger.info(
            "All transcripts complete for debate %s — queuing judging", debate_id
        )
        judging_msg = JudgingQueueMessage(debate_id=debate_id)
        send_message(JUDGING_QUEUE, judging_msg)
        logger.info("Sent judging message to %s", JUDGING_QUEUE)
    else:
        logger.info(
            "Transcript for speaker %s saved — awaiting remaining transcripts",
            speaker,
        )

    # 5. Delete the queue message (ACK successful processing)
    delete_message(TRANSCRIPTION_QUEUE, message_id, pop_receipt)
    logger.info("Deleted queue message %s", message_id)


# ---------------------------------------------------------------------------
# Background polling loop
# ---------------------------------------------------------------------------

async def poll_transcription_queue() -> None:
    """
    Continuously poll the transcription queue for new messages.

    On error the message is *not* deleted, so it will become visible again
    after the visibility timeout expires and can be retried.
    """
    logger.info(
        "Starting transcription queue poller (interval=%ds)",
        settings.poll_interval_seconds,
    )

    while True:
        try:
            messages = receive_messages(
                TRANSCRIPTION_QUEUE,
                max_messages=1,
                visibility_timeout=600,  # 10 min — enough for a 7-min speech
            )

            if not messages:
                await asyncio.sleep(settings.poll_interval_seconds)
                continue

            for msg in messages:
                try:
                    await process_message(msg)
                except Exception:
                    logger.exception(
                        "Failed to process message %s — it will be retried",
                        msg.get("message_id", "unknown"),
                    )
                    # Don't delete — let visibility timeout expire for retry

        except Exception:
            logger.exception(
                "Error polling transcription queue — will retry in %ds",
                settings.poll_interval_seconds,
            )
            await asyncio.sleep(settings.poll_interval_seconds)


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(application: FastAPI):
    """Start the background queue poller on startup, cancel it on shutdown."""
    task = asyncio.create_task(poll_transcription_queue())
    logger.info("Speech-to-Text service started on port %d", settings.port)
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        logger.info("Queue poller task cancelled")


app = FastAPI(
    title="AI Judge Copilot — Speech-to-Text Service",
    description=(
        "Polls the transcription queue, transcribes debate audio using "
        "Azure Speech Service, and uploads transcripts to blob storage."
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
        "service": "speech-to-text",
        "version": "0.1.0",
    }


# ---------------------------------------------------------------------------
# Local development entry-point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)

"""
API Gateway — FastAPI service for the AI Judge Copilot project.

Accepts multipart debate uploads, stores audio in Azure Blob Storage,
enqueues transcription jobs, and exposes status / results endpoints.
"""

import sys
import os
import logging
from uuid import uuid4

from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# ---------------------------------------------------------------------------
# Shared utilities live at the repo root; make them importable.
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from shared.blob_utils import upload_blob, upload_json, download_json, blob_exists  # noqa: E402
from shared.queue_utils import send_message, TRANSCRIPTION_QUEUE                    # noqa: E402
from shared.models import (                                                         # noqa: E402
    Speaker,
    DebateMetadata,
    DebateStatus,
    TranscriptionQueueMessage,
    JudgeResult,
    ChairResult,
)

from app.config import settings                                                     # noqa: E402
from app.models import (                                                            # noqa: E402
    DebateUploadResponse,
    DebateStatusResponse,
    HealthResponse,
    ErrorResponse,
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("api-gateway")

# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------
app = FastAPI(
    title="AI Judge Copilot — API Gateway",
    description="Accepts BP debate uploads and orchestrates the judging pipeline.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Ordered list of BP speakers (matches the form fields)
# ---------------------------------------------------------------------------
SPEAKER_KEYS: list[Speaker] = [
    Speaker.OG_PM,
    Speaker.OG_DPM,
    Speaker.OO_LO,
    Speaker.OO_DLO,
    Speaker.CG_MG,
    Speaker.CG_GW,
    Speaker.CO_MO,
    Speaker.CO_OW,
]


def _extension(filename: str | None) -> str:
    """Extract the file extension (without dot) from a filename."""
    if filename and "." in filename:
        return filename.rsplit(".", 1)[1].lower()
    return "webm"


# ---------------------------------------------------------------------------
# POST /debates  — upload a full BP debate
# ---------------------------------------------------------------------------
@app.post(
    "/debates",
    response_model=DebateUploadResponse,
    status_code=201,
    responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    summary="Upload a BP debate",
)
async def create_debate(
    motion: str = Form(..., description="The debate motion text"),
    infoslide: str | None = Form(None, description="Optional infoslide text"),
    og_pm: UploadFile = File(..., description="Prime Minister audio"),
    og_dpm: UploadFile = File(..., description="Deputy Prime Minister audio"),
    oo_lo: UploadFile = File(..., description="Leader of Opposition audio"),
    oo_dlo: UploadFile = File(..., description="Deputy Leader of Opposition audio"),
    cg_mg: UploadFile = File(..., description="Member of Government audio"),
    cg_gw: UploadFile = File(..., description="Government Whip audio"),
    co_mo: UploadFile = File(..., description="Member of Opposition audio"),
    co_ow: UploadFile = File(..., description="Opposition Whip audio"),
):
    """
    Accept 8 speaker audio files, store them in Azure Blob Storage,
    create metadata, and enqueue transcription jobs.
    """
    debate_id = str(uuid4())
    container = settings.debates_container

    # Map each Speaker enum value to the corresponding UploadFile
    speaker_files: dict[Speaker, UploadFile] = {
        Speaker.OG_PM: og_pm,
        Speaker.OG_DPM: og_dpm,
        Speaker.OO_LO: oo_lo,
        Speaker.OO_DLO: oo_dlo,
        Speaker.CG_MG: cg_mg,
        Speaker.CG_GW: cg_gw,
        Speaker.CO_MO: co_mo,
        Speaker.CO_OW: co_ow,
    }

    try:
        # ------------------------------------------------------------------
        # 1. Upload each audio file to blob storage
        # ------------------------------------------------------------------
        audio_blob_paths: dict[Speaker, str] = {}

        for speaker in SPEAKER_KEYS:
            file = speaker_files[speaker]
            ext = _extension(file.filename)
            blob_path = f"{debate_id}/audio/{speaker.value}.{ext}"

            content = await file.read()
            if not content:
                raise HTTPException(
                    status_code=400,
                    detail=f"Audio file for {speaker.value} is empty.",
                )

            upload_blob(container, blob_path, content, content_type=file.content_type or "audio/webm")
            audio_blob_paths[speaker] = blob_path
            logger.info("Uploaded %s (%d bytes)", blob_path, len(content))

        # ------------------------------------------------------------------
        # 2. Create and persist metadata
        # ------------------------------------------------------------------
        metadata = DebateMetadata(
            debate_id=debate_id,
            motion=motion,
            infoslide=infoslide,
            status=DebateStatus.UPLOADED,
        )
        upload_json(container, f"{debate_id}/metadata.json", metadata.model_dump())
        logger.info("Saved metadata for debate %s", debate_id)

        # ------------------------------------------------------------------
        # 3. Enqueue a transcription job for each speaker
        # ------------------------------------------------------------------
        for speaker in SPEAKER_KEYS:
            message = TranscriptionQueueMessage(
                debate_id=debate_id,
                speaker=speaker,
                audio_blob_path=audio_blob_paths[speaker],
            )
            send_message(TRANSCRIPTION_QUEUE, message)
            logger.info("Enqueued transcription for %s / %s", debate_id, speaker.value)

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to process debate upload")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return DebateUploadResponse(debate_id=debate_id, status="uploaded")


# ---------------------------------------------------------------------------
# GET /debates/{debate_id}/status
# ---------------------------------------------------------------------------
@app.get(
    "/debates/{debate_id}/status",
    response_model=DebateStatusResponse,
    responses={404: {"model": ErrorResponse}},
    summary="Get debate processing status",
)
async def get_debate_status(debate_id: str):
    """Return the current processing status for a debate."""
    container = settings.debates_container
    metadata_path = f"{debate_id}/metadata.json"

    if not blob_exists(container, metadata_path):
        raise HTTPException(status_code=404, detail="Debate not found.")

    try:
        data = download_json(container, metadata_path)
        metadata = DebateMetadata(**data)
    except Exception as exc:
        logger.exception("Error reading metadata for %s", debate_id)
        raise HTTPException(status_code=500, detail="Error reading debate metadata.") from exc

    return DebateStatusResponse(
        debate_id=metadata.debate_id,
        status=metadata.status.value,
        motion=metadata.motion,
        infoslide=metadata.infoslide,
        transcripts_completed=metadata.transcripts_completed,
        transcripts_total=metadata.transcripts_total,
        judges_completed=metadata.judges_completed,
        judges_total=metadata.judges_total,
        error_message=metadata.error_message,
    )


# ---------------------------------------------------------------------------
# GET /debates/{debate_id}/results
# ---------------------------------------------------------------------------
@app.get(
    "/debates/{debate_id}/results",
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    summary="Get final debate results",
)
async def get_debate_results(debate_id: str):
    """
    Return the chair's final results including individual judge results.
    Only available once the debate status is 'completed'.
    """
    container = settings.debates_container
    metadata_path = f"{debate_id}/metadata.json"

    if not blob_exists(container, metadata_path):
        raise HTTPException(status_code=404, detail="Debate not found.")

    try:
        data = download_json(container, metadata_path)
        metadata = DebateMetadata(**data)
    except Exception as exc:
        logger.exception("Error reading metadata for %s", debate_id)
        raise HTTPException(status_code=500, detail="Error reading debate metadata.") from exc

    if metadata.status == DebateStatus.FAILED:
        raise HTTPException(
            status_code=409,
            detail=f"Debate processing failed: {metadata.error_message or 'unknown error'}",
        )

    if metadata.status != DebateStatus.COMPLETED:
        raise HTTPException(
            status_code=409,
            detail=f"Results are not ready yet. Current status: {metadata.status.value}",
        )

    # Load the chair result
    chair_path = f"{debate_id}/judgments/chair_final.json"
    if not blob_exists(container, chair_path):
        raise HTTPException(status_code=404, detail="Chair result not found.")

    try:
        chair_data = download_json(container, chair_path)
    except Exception as exc:
        logger.exception("Error reading chair result for %s", debate_id)
        raise HTTPException(status_code=500, detail="Error reading results.") from exc

    # Transform to match frontend expected format
    judge_results = []
    for jr in chair_data.get("individual_judge_results", []):
        judge_results.append({
            "judge_id": jr.get("judge_id", ""),
            "judge_name": jr.get("judge_persona", jr.get("judge_name", "")),
            "ranking": jr.get("ranking", []),
            "rationale": jr.get("rationale", ""),
        })

    return {
        "debate_id": debate_id,
        "status": metadata.status.value,
        "motion": metadata.motion,
        "infoslide": metadata.infoslide,
        "final_ranking": chair_data.get("final_ranking", []),
        "chair_rationale": chair_data.get("rationale", ""),
        "judge_results": judge_results,
    }


# ---------------------------------------------------------------------------
# GET /health
# ---------------------------------------------------------------------------
@app.get("/health", response_model=HealthResponse, summary="Health check")
async def health_check():
    """Simple liveness probe."""
    return HealthResponse()


# ---------------------------------------------------------------------------
# Entrypoint for `python -m app.main`
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)

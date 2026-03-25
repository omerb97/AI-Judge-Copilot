"""Judge service — polls judging-queue and runs 5 AI judge personas in parallel."""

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
    download_blob_text,
    download_json,
    load_metadata,
    upload_json,
)
from shared.models import (  # noqa: E402
    ChairQueueMessage,
    DebateStatus,
    JudgingQueueMessage,
    Speaker,
    Team,
)
from shared.queue_utils import (  # noqa: E402
    CHAIR_QUEUE,
    JUDGING_QUEUE,
    delete_message,
    receive_messages,
    send_message,
)

from app.config import settings  # noqa: E402
from app.prompts import (  # noqa: E402
    JUDGE_PERSONAS,
    SPEAKING_ORDER,
    build_judge_prompt,
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("judge-service")


# ---------------------------------------------------------------------------
# Azure OpenAI client (lazy singleton)
# ---------------------------------------------------------------------------
_openai_client: AsyncAzureOpenAI | None = None


def get_openai_client() -> AsyncAzureOpenAI:
    """Return a cached async Azure OpenAI client."""
    global _openai_client
    if _openai_client is None:
        _openai_client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_ai_endpoint,
            api_key=settings.azure_ai_key,
            api_version="2024-12-01-preview",
        )
    return _openai_client


# ---------------------------------------------------------------------------
# Metadata helpers (blob-lease based atomic update — same pattern as STT)
# ---------------------------------------------------------------------------

def _acquire_blob_lease(container_name: str, blob_path: str, lease_duration: int = 30):
    """
    Acquire an exclusive blob lease for atomic metadata updates.

    Returns (lease, blob_client).
    """
    from azure.storage.blob import BlobLeaseClient
    from shared.blob_utils import get_container_client

    container = get_container_client(container_name)
    blob_client = container.get_blob_client(blob_path)
    lease = BlobLeaseClient(blob_client)
    lease.acquire(lease_duration=lease_duration)
    return lease, blob_client


def _update_metadata_judge_complete(debate_id: str, judge_id: str) -> bool:
    """
    Atomically increment ``judges_completed`` on the debate metadata.

    Returns ``True`` when all judges have completed (i.e. this was the last
    one), signalling that the chair-judge can be triggered.
    """
    blob_path = f"{debate_id}/metadata.json"
    lease, blob_client = _acquire_blob_lease(settings.debates_container, blob_path)

    try:
        # Read under lease
        raw = blob_client.download_blob(lease=lease).readall()
        metadata = json.loads(raw.decode("utf-8"))

        metadata["judges_completed"] = metadata.get("judges_completed", 0) + 1
        metadata["status"] = DebateStatus.JUDGING.value
        metadata["updated_at"] = datetime.utcnow().isoformat()

        all_done = metadata["judges_completed"] >= metadata.get("judges_total", 5)
        if all_done:
            metadata["status"] = DebateStatus.CHAIR_DELIBERATING.value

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
            pass  # lease will auto-expire


# ---------------------------------------------------------------------------
# Rules fetcher
# ---------------------------------------------------------------------------

async def fetch_rules() -> str:
    """Fetch BP debate rules from the rules-service."""
    url = f"{settings.rules_service_url}/rules/text"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text


# ---------------------------------------------------------------------------
# Transcript downloader
# ---------------------------------------------------------------------------

def download_all_transcripts(debate_id: str) -> dict[str, str]:
    """
    Download all 8 speaker transcripts from blob storage.

    Returns a dict mapping speaker key → transcript text.
    Missing transcripts are logged as warnings and set to a placeholder.
    """
    transcripts: dict[str, str] = {}
    for speaker_key in SPEAKING_ORDER:
        blob_path = f"{debate_id}/transcripts/{speaker_key}.txt"
        try:
            transcripts[speaker_key] = download_blob_text(
                settings.debates_container, blob_path
            )
        except Exception:
            logger.warning(
                "Transcript not found for debate=%s speaker=%s",
                debate_id, speaker_key,
            )
            transcripts[speaker_key] = "[Transcript not available]"
    return transcripts


# ---------------------------------------------------------------------------
# Single judge execution
# ---------------------------------------------------------------------------

def _extract_json_from_response(text: str) -> dict:
    """
    Extract and parse JSON from the model response.

    Handles cases where the model wraps JSON in markdown code fences or
    includes extra text around the JSON object.
    """
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting from markdown code fences
    fence_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding the outermost { ... } block
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Could not extract valid JSON from model response:\n{text[:500]}")


def _validate_judge_result(result: dict) -> dict:
    """Validate that the judge result has the expected structure."""
    if "ranking" not in result:
        raise ValueError("Judge result missing 'ranking' field")
    if "rationale" not in result:
        raise ValueError("Judge result missing 'rationale' field")

    ranking = result["ranking"]
    if len(ranking) != 4:
        raise ValueError(f"Expected 4 team rankings, got {len(ranking)}")

    teams_seen = set()
    ranks_seen = set()
    valid_teams = {"OG", "OO", "CG", "CO"}

    for entry in ranking:
        team = entry.get("team", "").upper()
        rank = entry.get("rank")

        if team not in valid_teams:
            raise ValueError(f"Invalid team '{team}', expected one of {valid_teams}")
        if rank not in (1, 2, 3, 4):
            raise ValueError(f"Invalid rank {rank}, expected 1-4")
        if team in teams_seen:
            raise ValueError(f"Duplicate team '{team}' in ranking")
        if rank in ranks_seen:
            raise ValueError(f"Duplicate rank {rank} in ranking")

        teams_seen.add(team)
        ranks_seen.add(rank)
        # Normalise team to uppercase
        entry["team"] = team

    if teams_seen != valid_teams:
        missing = valid_teams - teams_seen
        raise ValueError(f"Missing teams in ranking: {missing}")

    return result


async def run_single_judge(
    judge_id: str,
    debate_id: str,
    rules_text: str,
    motion: str,
    infoslide: str | None,
    transcripts: dict[str, str],
    max_retries: int = 2,
) -> dict:
    """
    Run a single AI judge and return the parsed result.

    Retries on JSON parse errors or validation failures.
    """
    persona = JUDGE_PERSONAS[judge_id]
    system_prompt, user_prompt = build_judge_prompt(
        judge_id=judge_id,
        rules_text=rules_text,
        motion=motion,
        infoslide=infoslide,
        transcripts=transcripts,
    )

    client = get_openai_client()
    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            logger.info(
                "Judge %s (%s) — calling AI model (attempt %d/%d)",
                judge_id, persona["name"], attempt + 1, max_retries + 1,
            )

            response = await client.chat.completions.create(
                model=settings.azure_ai_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.7,
                max_tokens=4096,
                response_format={"type": "json_object"},
            )

            raw_text = response.choices[0].message.content or ""
            logger.info(
                "Judge %s — received %d chars from model", judge_id, len(raw_text)
            )

            # Parse and validate
            result = _extract_json_from_response(raw_text)
            result = _validate_judge_result(result)

            # Enrich with judge metadata
            result["judge_id"] = judge_id
            result["judge_persona"] = persona["name"]
            result["timestamp"] = datetime.utcnow().isoformat()

            logger.info(
                "Judge %s (%s) — ranking: %s",
                judge_id,
                persona["name"],
                " > ".join(
                    f"{r['rank']}.{r['team']}" for r in sorted(result["ranking"], key=lambda x: x["rank"])
                ),
            )

            return result

        except Exception as e:
            last_error = e
            logger.warning(
                "Judge %s — attempt %d failed: %s", judge_id, attempt + 1, str(e)
            )
            if attempt < max_retries:
                await asyncio.sleep(2 ** attempt)  # exponential backoff

    # All retries exhausted
    raise RuntimeError(
        f"Judge {judge_id} ({persona['name']}) failed after {max_retries + 1} "
        f"attempts: {last_error}"
    )


# ---------------------------------------------------------------------------
# Core debate processing
# ---------------------------------------------------------------------------

async def process_debate(debate_id: str) -> None:
    """
    Process a debate through all judge personas.

    1. Download transcripts and motion
    2. Fetch rules from rules-service
    3. Run all judges in parallel
    4. Save results and update metadata
    5. Trigger chair-judge when all judges complete
    """
    logger.info("Processing debate %s — starting judge panel", debate_id)

    # 1. Load metadata for motion and infoslide
    metadata = load_metadata(debate_id)
    motion = metadata.motion
    infoslide = metadata.infoslide
    logger.info("Debate motion: %s", motion[:100])

    # 2. Download all 8 transcripts
    logger.info("Downloading transcripts for debate %s", debate_id)
    transcripts = download_all_transcripts(debate_id)
    available = sum(1 for v in transcripts.values() if v != "[Transcript not available]")
    logger.info("Downloaded %d/8 transcripts", available)

    # 3. Fetch BP rules from rules-service
    logger.info("Fetching BP debate rules from %s", settings.rules_service_url)
    try:
        rules_text = await fetch_rules()
        logger.info("Fetched rules — %d characters", len(rules_text))
    except Exception as e:
        logger.error("Failed to fetch rules: %s — using fallback", str(e))
        rules_text = (
            "Use standard British Parliamentary debate judging criteria. "
            "Rank teams 1st–4th based on argument quality, engagement, "
            "strategy, and overall persuasiveness."
        )

    # 4. Determine which judges to run
    judge_ids = [f"judge_{i}" for i in range(1, settings.num_judges + 1)]
    logger.info("Running %d judges in parallel: %s", len(judge_ids), judge_ids)

    # 5. Run all judges in parallel
    tasks = [
        run_single_judge(
            judge_id=jid,
            debate_id=debate_id,
            rules_text=rules_text,
            motion=motion,
            infoslide=infoslide,
            transcripts=transcripts,
        )
        for jid in judge_ids
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    # 6. Process results — save each judge's output and update metadata
    successful_count = 0
    for judge_id, result in zip(judge_ids, results):
        if isinstance(result, Exception):
            logger.error(
                "Judge %s failed for debate %s: %s",
                judge_id, debate_id, str(result),
            )
            continue

        # Save judge result to blob storage
        blob_path = f"{debate_id}/judgments/{judge_id}.json"
        try:
            upload_json(settings.debates_container, blob_path, result)
            logger.info("Saved judgment to %s", blob_path)
        except Exception as e:
            logger.error("Failed to save %s: %s", blob_path, str(e))
            continue

        # Atomically update metadata counter
        try:
            all_done = _update_metadata_judge_complete(debate_id, judge_id)
            successful_count += 1

            if all_done:
                logger.info(
                    "All judges complete for debate %s — triggering chair judge",
                    debate_id,
                )
                chair_msg = ChairQueueMessage(
                    debate_id=debate_id,
                    judge_count=successful_count,
                )
                send_message(CHAIR_QUEUE, chair_msg)
                logger.info("Sent message to %s", CHAIR_QUEUE)

        except Exception as e:
            logger.error(
                "Failed to update metadata for judge %s: %s", judge_id, str(e)
            )

    logger.info(
        "Debate %s — %d/%d judges completed successfully",
        debate_id, successful_count, len(judge_ids),
    )


# ---------------------------------------------------------------------------
# Background polling loop
# ---------------------------------------------------------------------------

async def poll_judging_queue() -> None:
    """
    Continuously poll the judging queue for new debates to judge.

    On error the message is *not* deleted, so it will become visible again
    after the visibility timeout expires and can be retried.
    """
    logger.info(
        "Starting judging queue poller (interval=%ds)",
        settings.poll_interval_seconds,
    )

    while True:
        try:
            messages = receive_messages(
                JUDGING_QUEUE,
                max_messages=1,
                # 15 min visibility — enough for 5 parallel LLM calls
                visibility_timeout=900,
            )

            if not messages:
                await asyncio.sleep(settings.poll_interval_seconds)
                continue

            for msg in messages:
                try:
                    body = msg["body"]
                    queue_msg = JudgingQueueMessage(**body)
                    debate_id = queue_msg.debate_id

                    logger.info(
                        "Received judging request for debate %s", debate_id
                    )

                    await process_debate(debate_id)

                    # ACK — delete the queue message
                    delete_message(
                        JUDGING_QUEUE,
                        msg["message_id"],
                        msg["pop_receipt"],
                    )
                    logger.info("Deleted queue message %s", msg["message_id"])

                except Exception:
                    logger.exception(
                        "Failed to process judging message %s — it will be retried",
                        msg.get("message_id", "unknown"),
                    )
                    # Don't delete — let visibility timeout expire for retry

        except Exception:
            logger.exception(
                "Error polling judging queue — will retry in %ds",
                settings.poll_interval_seconds,
            )
            await asyncio.sleep(settings.poll_interval_seconds)


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(application: FastAPI):
    """Start the background queue poller on startup, cancel it on shutdown."""
    task = asyncio.create_task(poll_judging_queue())
    logger.info("Judge service started on port %d", settings.port)
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        logger.info("Queue poller task cancelled")


app = FastAPI(
    title="AI Judge Copilot — Judge Service",
    description=(
        "Polls the judging queue, runs 5 AI judge personas in parallel "
        "against debate transcripts, and saves structured rankings to "
        "blob storage."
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
        "service": "judge-service",
        "version": "0.1.0",
        "num_judges": settings.num_judges,
    }


# ---------------------------------------------------------------------------
# Local development entry-point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)

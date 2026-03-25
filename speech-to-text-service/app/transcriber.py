"""Azure Speech Service transcription logic."""

import asyncio
import logging
import os
import tempfile

import azure.cognitiveservices.speech as speechsdk

logger = logging.getLogger(__name__)


async def transcribe_audio(
    audio_data: bytes,
    speech_key: str,
    speech_region: str,
    language: str = "en-US",
) -> str:
    """
    Transcribe audio bytes using Azure Cognitive Services Speech SDK.

    Uses continuous recognition to handle long audio files (debate speeches
    are typically ~7 minutes). The SDK fires ``recognized`` events for each
    sentence-level segment; we collect them all and join into a single
    transcript string.

    Args:
        audio_data: Raw audio bytes (WAV format expected).
        speech_key: Azure Speech Service subscription key.
        speech_region: Azure region for the Speech Service endpoint.
        language: BCP-47 language tag for recognition (default ``en-US``).

    Returns:
        The full transcription as a single string.

    Raises:
        RuntimeError: If the recognition session is cancelled due to an error.
    """
    # Write audio to a temp file — the SDK requires a file path for AudioConfig
    tmp_fd, temp_path = tempfile.mkstemp(suffix=".wav")
    try:
        os.write(tmp_fd, audio_data)
        os.close(tmp_fd)

        speech_config = speechsdk.SpeechConfig(
            subscription=speech_key,
            region=speech_region,
        )
        speech_config.speech_recognition_language = language
        # Enable detailed output for better accuracy
        speech_config.output_format = speechsdk.OutputFormat.Simple

        audio_config = speechsdk.AudioConfig(filename=temp_path)
        recognizer = speechsdk.SpeechRecognizer(
            speech_config=speech_config,
            audio_config=audio_config,
        )

        all_results: list[str] = []
        done_event = asyncio.Event()
        cancellation_error: list[str] = []  # mutable container for error capture

        def on_recognized(evt: speechsdk.SpeechRecognitionEventArgs) -> None:
            if evt.result.reason == speechsdk.ResultReason.RecognizedSpeech:
                all_results.append(evt.result.text)
                logger.debug("Recognized segment: %s", evt.result.text[:80])
            elif evt.result.reason == speechsdk.ResultReason.NoMatch:
                logger.debug("No speech recognized in segment")

        def on_session_stopped(evt: speechsdk.SessionEventArgs) -> None:
            logger.info("Speech recognition session stopped")
            done_event.set()

        def on_canceled(evt: speechsdk.SpeechRecognitionCanceledEventArgs) -> None:
            details = evt.cancellation_details
            if details.reason == speechsdk.CancellationReason.Error:
                error_msg = (
                    f"Speech recognition cancelled due to error: "
                    f"code={details.error_code}, detail={details.error_details}"
                )
                logger.error(error_msg)
                cancellation_error.append(error_msg)
            else:
                logger.info(
                    "Speech recognition cancelled: reason=%s", details.reason
                )
            done_event.set()

        recognizer.recognized.connect(on_recognized)
        recognizer.session_stopped.connect(on_session_stopped)
        recognizer.canceled.connect(on_canceled)

        logger.info("Starting continuous recognition…")
        recognizer.start_continuous_recognition()

        # Wait for the recognition session to finish
        await done_event.wait()

        recognizer.stop_continuous_recognition()

        if cancellation_error:
            raise RuntimeError(cancellation_error[0])

        transcript = " ".join(all_results)
        logger.info(
            "Transcription complete — %d segments, %d characters",
            len(all_results),
            len(transcript),
        )
        return transcript

    finally:
        # Always clean up the temp file
        try:
            os.unlink(temp_path)
        except OSError:
            pass

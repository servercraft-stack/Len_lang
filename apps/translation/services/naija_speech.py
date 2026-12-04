import logging
import os
import time
from typing import Optional

import requests
from django.conf import settings


logger = logging.getLogger(__name__)

NAIJA_SPEECH_URL = "https://asr.naijallm.com/v1/audio/speech"
DEFAULT_READ_TIMEOUT_SECONDS = 300
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
MAX_RETRY_ATTEMPTS = 3
NAIJA_LANGUAGE_CODES = {
    "yor": "yo",
    "ibo": "ig",
    "hau": "ha",
}


class NaijaSpeechError(Exception):
    """A safe, user-facing error returned by the Nigerian TTS provider."""

    def __init__(self, message: str, *, code: str = "SPEECH_UNAVAILABLE", http_status: int = 502):
        self.code = code
        self.http_status = http_status
        super().__init__(message)


class NaijaSpeechService:
    def __init__(self, api_key: Optional[str] = None):
        # The provider's documentation calls this NAIJA_ASR_KEY.  Retain the
        # original project-specific name as the preferred alias so existing
        # deployments do not need a configuration change.
        configured_key = (
            getattr(settings, "NAIJA_SPEECH_API_KEY", "")
            or os.getenv("NAIJA_SPEECH_API_KEY", "")
            or os.getenv("NAIJA_ASR_KEY", "")
        )
        self.api_key = (api_key if api_key is not None else configured_key).strip()
        self.read_timeout = int(
            getattr(settings, "NAIJA_SPEECH_READ_TIMEOUT_SECONDS", DEFAULT_READ_TIMEOUT_SECONDS)
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def synthesize(self, text: str, language_code: str) -> tuple[bytes, str]:
        language = NAIJA_LANGUAGE_CODES.get((language_code or "").lower())
        if not language:
            raise NaijaSpeechError("Audio pronunciation is currently available here only for Yoruba, Igbo, and Hausa.")
        if not self.api_key:
            raise NaijaSpeechError("Nigerian speech is not configured. Add NAIJA_SPEECH_API_KEY to the server environment.")

        clean_text = (text or "").strip()
        if not clean_text:
            raise NaijaSpeechError("No translated text was provided for speech.")
        if len(clean_text) > 1000:
            raise NaijaSpeechError("Speech input must be 1,000 characters or fewer.")

        response = None
        for attempt in range(MAX_RETRY_ATTEMPTS):
            try:
                response = requests.post(
                    NAIJA_SPEECH_URL,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "input": clean_text,
                        "language": language,
                    },
                    # Naija Speech documents that the first request after an
                    # idle period can take one or two minutes to load a model.
                    timeout=(5, self.read_timeout),
                )
            except requests.Timeout as exc:
                logger.warning("Naija Speech timed out after %ss", self.read_timeout)
                raise NaijaSpeechError(
                    "The pronunciation service is still starting. Please try again in a moment."
                ) from exc
            except requests.RequestException as exc:
                logger.warning("Naija Speech request failed: %s", exc)
                raise NaijaSpeechError("Could not reach the Nigerian speech service. Please try again.") from exc

            if response.status_code not in RETRYABLE_STATUS_CODES or attempt == MAX_RETRY_ATTEMPTS - 1:
                break

            retry_after = response.headers.get("Retry-After")
            try:
                delay = int(retry_after) if retry_after else 2 ** (attempt + 1)
            except ValueError:
                delay = 2 ** (attempt + 1)
            logger.info("Naija Speech returned %s; retrying in %ss", response.status_code, delay)
            time.sleep(delay)

        if response is None or not response.ok:
            if response is None:
                raise NaijaSpeechError("The Nigerian speech service did not return a response.")
            try:
                error = response.json().get("error", {})
                message = error.get("message")
                provider_code = error.get("code")
                request_id = error.get("request_id") or response.headers.get("X-Request-Id")
            except ValueError:
                message = None
                provider_code = None
                request_id = response.headers.get("X-Request-Id")

            logger.warning(
                "Naija Speech rejected request: status=%s code=%s request_id=%s",
                response.status_code,
                provider_code,
                request_id,
            )
            if response.status_code == 401:
                raise NaijaSpeechError(
                    "Naija Speech rejected the server API key. Replace NAIJA_SPEECH_API_KEY and restart Django.",
                    code="SPEECH_AUTH_FAILED",
                    http_status=503,
                )
            if response.status_code == 429:
                raise NaijaSpeechError(
                    "Naija Speech rate limit reached. Please wait and try pronunciation again.",
                    code="SPEECH_RATE_LIMITED",
                    http_status=429,
                )
            if response.status_code in {500, 502, 503, 504}:
                raise NaijaSpeechError(
                    "Naija Speech is temporarily unavailable. Please try pronunciation again shortly.",
                    code="SPEECH_PROVIDER_UNAVAILABLE",
                    http_status=503,
                )
            raise NaijaSpeechError(
                message or "The Nigerian speech service could not generate audio. Please try again.",
                code="SPEECH_PROVIDER_ERROR",
            )

        content_type = response.headers.get("Content-Type", "audio/mpeg").split(";", 1)[0]
        if not content_type.startswith("audio/") or not response.content:
            logger.warning("Naija Speech returned an unexpected response type: %s", content_type)
            raise NaijaSpeechError("The Nigerian speech service returned invalid audio.")

        return response.content, content_type

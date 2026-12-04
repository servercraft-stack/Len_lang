"""Server-side adapter for YarnGPT's low-latency text-to-speech API."""

import logging
import os
from typing import Optional
from urllib.parse import urljoin

import requests
from django.conf import settings


logger = logging.getLogger(__name__)
DEFAULT_BASE_URL = "https://api.yarngpt.ai"
DEFAULT_READ_TIMEOUT_SECONDS = 120
LANGUAGE_CODES = {"yor": "yo", "ibo": "ig", "hau": "ha", "eng": "en"}


class YarnGPTSpeechError(Exception):
    def __init__(self, message: str, *, code: str = "SPEECH_UNAVAILABLE", http_status: int = 503):
        self.code = code
        self.http_status = http_status
        super().__init__(message)


class YarnGPTSpeechService:
    """Create and fetch a YarnGPT streaming TTS ticket on behalf of the browser."""

    def __init__(self, api_key: Optional[str] = None):
        configured_key = getattr(settings, "YARNGPT_API_KEY", "") or os.getenv("YARNGPT_API_KEY", "")
        self.api_key = (api_key if api_key is not None else configured_key).strip()
        self.base_url = (
            getattr(settings, "YARNGPT_BASE_URL", "") or os.getenv("YARNGPT_BASE_URL", DEFAULT_BASE_URL)
        ).rstrip("/")
        self.read_timeout = int(
            getattr(settings, "YARNGPT_READ_TIMEOUT_SECONDS", DEFAULT_READ_TIMEOUT_SECONDS)
        )
        self.voice = (getattr(settings, "YARNGPT_VOICE", "") or os.getenv("YARNGPT_VOICE", "")).strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def synthesize(self, text: str, language_code: str) -> tuple[bytes, str]:
        language = LANGUAGE_CODES.get((language_code or "").lower())
        if not language:
            raise YarnGPTSpeechError("Audio pronunciation is currently available only for Yoruba, Igbo, Hausa, and English.", http_status=400)
        if not self.api_key:
            raise YarnGPTSpeechError("YarnGPT is not configured. Add YARNGPT_API_KEY to the server environment.")

        clean_text = (text or "").strip()
        if not clean_text:
            raise YarnGPTSpeechError("No translated text was provided for speech.", code="EMPTY_INPUT", http_status=400)
        if len(clean_text) > 15_000:
            raise YarnGPTSpeechError("Speech input must be 15,000 characters or fewer.", code="INPUT_TOO_LONG", http_status=400)

        # Send exactly the word or phrase the learner selected.  Repeating a
        # short word to satisfy an old provider minimum makes pronunciation
        # practice confusing, especially for Yoruba, Igbo, and Hausa.
        payload = {"text": clean_text, "output_format": "mp3"}
        # The catalogue is the source of truth for voice identifiers. Some
        # YarnGPT deployments require a voice even when their docs describe a
        # default, so select the current language voice when none is configured.
        if voice := self._voice_for(language):
            payload["voice"] = voice

        # The ticket route is the provider's low-latency TTS route. The
        # conversation endpoint can be unavailable for accounts without its
        # realtime capability, so it is not suitable as the only pronunciation
        # path. The API key remains server-side in both requests below.
        try:
            ticket_response = requests.post(
                f"{self.base_url}/api/v1/tts/prepare",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=(5, self.read_timeout),
            )
        except requests.RequestException as exc:
            logger.warning("YarnGPT TTS ticket request failed: %s", exc)
            raise YarnGPTSpeechError("Could not reach YarnGPT. Please try again shortly.") from exc

        if not ticket_response.ok:
            error = self._provider_error(ticket_response, stage="ticket creation")
            # YarnGPT enforces an undocumented minimum even on its job route.
            # Retry with punctuation-only pauses: the word is still present
            # once, and the voice has no extra words to say.
            if error.code == "INPUT_TOO_SHORT" and "…" not in clean_text:
                return self.synthesize(
                    self._punctuation_padded_pronunciation_text(clean_text), language_code
                )
            raise error

        try:
            stream_path = ticket_response.json()["stream_url"]
        except (ValueError, KeyError, TypeError) as exc:
            raise YarnGPTSpeechError("YarnGPT returned an invalid speech ticket.") from exc

        try:
            audio_response = requests.get(urljoin(f"{self.base_url}/", stream_path), timeout=(5, self.read_timeout))
        except requests.RequestException as exc:
            logger.warning("YarnGPT audio stream request failed: %s", exc)
            raise YarnGPTSpeechError("YarnGPT could not deliver the audio. Please try again shortly.") from exc

        if not audio_response.ok:
            raise self._provider_error(audio_response, stage="audio streaming")

        content_type = audio_response.headers.get("Content-Type", "audio/mpeg").split(";", 1)[0]
        audio = audio_response.content
        if not content_type.startswith("audio/") or not audio:
            logger.warning("YarnGPT returned unexpected audio: %s", content_type)
            raise YarnGPTSpeechError("YarnGPT returned invalid audio.")
        return audio, content_type

    @staticmethod
    def _punctuation_padded_pronunciation_text(text: str) -> str:
        """Meet YarnGPT's length check with pauses, never repeated words."""
        minimum_characters = 24
        padded = text
        while len(padded) < minimum_characters:
            padded += " …"
        return padded

    def _voice_for(self, language: str) -> str:
        if self.voice:
            return self.voice
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/voices",
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=(5, 15),
            )
            if not response.ok:
                return ""
            catalogue = response.json()
            voices = catalogue.get("data") or catalogue.get("voices") or catalogue.get("items") or []
        except (requests.RequestException, ValueError, AttributeError):
            return ""
        matching = [voice for voice in voices if voice.get("language") == language]
        selected = next((voice for voice in matching if voice.get("default")), None)
        selected = selected or (matching[0] if matching else None)
        # YarnGPT's API has called this field both `name` and `id`; accept
        # either shape so a catalogue update cannot break pronunciation.
        return (selected or {}).get("name") or (selected or {}).get("id") or ""

    @staticmethod
    def _provider_error(response: requests.Response, *, stage: str) -> YarnGPTSpeechError:
        request_id = response.headers.get("X-Request-Id")
        try:
            error = response.json()
            envelope = error.get("error", error) if isinstance(error, dict) else {}
            code = envelope.get("code")
            details = envelope.get("details") or {}
            message = envelope.get("user_message") or envelope.get("message") or error.get("detail")
            if code == "INVALID_INPUT" and isinstance(details, dict) and details.get("errors"):
                message = f"{message or 'Request validation failed.'} {details['errors']}"
        except (ValueError, AttributeError):
            code = message = details = None
        logger.warning(
            "YarnGPT rejected speech request during %s: url=%s status=%s code=%s request_id=%s detail=%s",
            stage,
            response.url,
            response.status_code,
            code,
            request_id,
            message,
        )
        if response.status_code == 401:
            return YarnGPTSpeechError("YarnGPT rejected the server API key. Replace YARNGPT_API_KEY and restart Django.", code="SPEECH_AUTH_FAILED")
        if response.status_code == 429:
            return YarnGPTSpeechError("YarnGPT rate limit reached. Please wait and try again.", code="SPEECH_RATE_LIMITED", http_status=429)
        if response.status_code == 422:
            return YarnGPTSpeechError(message or "YarnGPT could not process this pronunciation.", code=code or "SPEECH_INVALID_INPUT", http_status=400)
        if not isinstance(message, str):
            message = str(message) if message else None
        return YarnGPTSpeechError(message or "YarnGPT could not generate audio. Please try again.", code=code or "SPEECH_PROVIDER_ERROR")

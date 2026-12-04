import json
import time
from dataclasses import asdict, dataclass

from django.conf import settings

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None


class PronunciationServiceError(Exception):
    def __init__(self, code, message, http_status):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(message)


@dataclass(frozen=True)
class PronunciationFeedback:
    overall_assessment: str
    tone_and_pitch_notes: str
    vowel_and_consonant_notes: str
    actionable_tip: str


@dataclass(frozen=True)
class PronunciationEvaluation:
    heard_transcription: str
    is_acceptable: bool
    confidence: str
    pronunciation_feedback: PronunciationFeedback

    def to_dict(self):
        return asdict(self)


PRONUNCIATION_SCHEMA = {
    "type": "object",
    "properties": {
        "heard_transcription": {"type": "string"},
        "is_acceptable": {"type": "boolean"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "pronunciation_feedback": {
            "type": "object",
            "properties": {
                "overall_assessment": {"type": "string"},
                "tone_and_pitch_notes": {"type": "string"},
                "vowel_and_consonant_notes": {"type": "string"},
                "actionable_tip": {"type": "string"},
            },
            "required": ["overall_assessment", "tone_and_pitch_notes", "vowel_and_consonant_notes", "actionable_tip"],
        },
    },
    "required": ["heard_transcription", "is_acceptable", "confidence", "pronunciation_feedback"],
}


class GeminiPronunciationService:
    max_retries = 2
    retry_delay_seconds = 0.25

    def __init__(self, api_key=None, model=None, client=None, sleep=time.sleep):
        self.api_key = (api_key if api_key is not None else settings.GEMINI_API_KEY).strip()
        self.model = (model if model is not None else settings.GEMINI_PRONUNCIATION_MODEL).strip()
        if self.model == "gemini-2.5-flash":
            self.model = "gemini-3.5-flash-lite"
        self.client = client
        self.sleep = sleep

    def evaluate(self, audio_bytes, mime_type, language, target_word, meaning="", phonetic_hint=""):
        if not self.api_key:
            raise PronunciationServiceError("API_KEY_MISSING", "Pronunciation checking is not configured.", 503)
        if genai is None or types is None:
            raise PronunciationServiceError("SDK_UNAVAILABLE", "Pronunciation checking is temporarily unavailable.", 503)
        client = self.client or genai.Client(api_key=self.api_key)
        prompt = self._prompt(language, target_word, meaning, phonetic_hint)
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=PRONUNCIATION_SCHEMA,
        )
        for attempt in range(self.max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=[prompt, types.Part.from_bytes(data=audio_bytes, mime_type=mime_type)],
                    config=config,
                )
                return self._parse_response(response)
            except Exception as error:
                if self._is_transient(error) and attempt < self.max_retries:
                    self.sleep(self.retry_delay_seconds * (2 ** attempt))
                    continue
                raise self._service_error(error) from error

    def _prompt(self, language, target_word, meaning, phonetic_hint):
        return (
            "You are an encouraging expert pronunciation coach for African languages. "
            f"The learner is practicing {target_word!r} in {language}. "
            f"English meaning or context: {meaning or 'not supplied'}. "
            f"Phonetic hint: {phonetic_hint or 'not supplied'}. "
            "Listen directly to the actual audio. Do not assume the learner said the target. "
            "Evaluate pitch and lexical tone, vowels, consonants, syllable timing, and stress. "
            "For tonal languages including Yoruba, Igbo, Twi, and Zulu, assess tone carefully because it can alter meaning. "
            "If the audio is silent, very noisy, or cuts off speech, set is_acceptable to false and confidence to low, then clearly ask the learner to record again. "
            "Keep every response concise, kind, beginner-friendly, and avoid unexplained IPA jargon."
        )

    def _parse_response(self, response):
        raw = getattr(response, "text", None)
        if not raw:
            raise PronunciationServiceError("INVALID_MODEL_RESPONSE", "The pronunciation service returned no evaluation.", 502)
        try:
            data = json.loads(raw)
            feedback = data["pronunciation_feedback"]
            evaluation = PronunciationEvaluation(
                heard_transcription=self._string(data["heard_transcription"]),
                is_acceptable=self._boolean(data["is_acceptable"]),
                confidence=data["confidence"],
                pronunciation_feedback=PronunciationFeedback(
                    overall_assessment=self._string(feedback["overall_assessment"]),
                    tone_and_pitch_notes=self._string(feedback["tone_and_pitch_notes"]),
                    vowel_and_consonant_notes=self._string(feedback["vowel_and_consonant_notes"]),
                    actionable_tip=self._string(feedback["actionable_tip"]),
                ),
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise PronunciationServiceError("INVALID_MODEL_RESPONSE", "The pronunciation service returned an invalid evaluation.", 502) from error
        if evaluation.confidence not in {"high", "medium", "low"}:
            raise PronunciationServiceError("INVALID_MODEL_RESPONSE", "The pronunciation service returned an invalid evaluation.", 502)
        return evaluation.to_dict()

    @staticmethod
    def _string(value):
        if not isinstance(value, str):
            raise ValueError("Expected string")
        return value

    @staticmethod
    def _boolean(value):
        if not isinstance(value, bool):
            raise ValueError("Expected boolean")
        return value

    @staticmethod
    def _is_transient(error):
        status_code = getattr(error, "status_code", None) or getattr(error, "code", None)
        return status_code in {429, 500, 502, 503, 504} or error.__class__.__name__ in {
            "ResourceExhausted",
            "ServiceUnavailable",
            "InternalServerError",
        }

    @staticmethod
    def _service_error(error):
        if isinstance(error, PronunciationServiceError):
            return error
        status_code = getattr(error, "status_code", None) or getattr(error, "code", None)
        if status_code in {429, 500, 502, 503, 504}:
            return PronunciationServiceError("GEMINI_UNAVAILABLE", "Pronunciation checking is temporarily unavailable. Please try again.", 503)
        return PronunciationServiceError("GEMINI_FAILURE", "Pronunciation checking could not be completed. Please try again.", 502)

import json
import logging
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Iterator
import requests
from django.conf import settings

logger = logging.getLogger(__name__)

GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

AVAILABLE_MODELS = [
    {
        "id": "gemini-3.5-flash-lite",
        "name": "Gemini 3.5 Flash Lite",
        "description": "High-throughput, low-congestion model optimized for translation scaling",
        "recommended": True,
    },
    {
        "id": "gemini-3.8-flash",
        "name": "Gemini 3.8 Flash",
        "description": "Fastest and latest generation model, outstanding for multilingual translation and tone preservation",
        "recommended": False,
    },
    {
        "id": "gemini-3.8-pro",
        "name": "Gemini 3.8 Pro",
        "description": "Maximum reasoning capability for complex literary or philosophical text",
        "recommended": False,
    },
    {
        "id": "gemini-2.0-flash",
        "name": "Gemini 2.0 Flash",
        "description": "High speed Gemini 2.0 generation model",
        "recommended": False,
    },
    {
        "id": "gemini-1.5-flash",
        "name": "Gemini 1.5 Flash",
        "description": "Standard efficiency model for everyday translations",
        "recommended": False,
    },
]

MODEL_DEPRECATION_ALIASES = {
    "gemini-2.5-flash": "gemini-3.5-flash-lite",
    "gemini-2.5-pro": "gemini-3.8-flash",
    "gemini-3.8-pro": "gemini-3.8-flash",
}


def normalize_model_name(model_name: Optional[str]) -> str:
    cleaned = (model_name or "").strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/"):]
    return MODEL_DEPRECATION_ALIASES.get(cleaned, cleaned) or "gemini-3.5-flash-lite"

SUPPORTED_LANGUAGES = [
    {"code": "auto", "name": "Auto-Detect Language", "is_tonal": False, "category": "auto"},
    {"code": "yor", "name": "Yoruba (Èdè Yorùbá)", "is_tonal": True, "category": "african"},
    {"code": "ibo", "name": "Igbo (Asụsụ Igbo)", "is_tonal": True, "category": "african"},
    {"code": "hau", "name": "Hausa (Harshen Hausa)", "is_tonal": True, "category": "african"},
    {"code": "swa", "name": "Swahili (Kiswahili)", "is_tonal": False, "category": "african"},
    {"code": "zul", "name": "Zulu (isiZulu)", "is_tonal": True, "category": "african"},
    {"code": "amh", "name": "Amharic (አማርኛ)", "is_tonal": False, "category": "african"},
    {"code": "eng", "name": "English", "is_tonal": False, "category": "world"},
    {"code": "fra", "name": "French (Français)", "is_tonal": False, "category": "world"},
    {"code": "spa", "name": "Spanish (Español)", "is_tonal": False, "category": "world"},
    {"code": "deu", "name": "German (Deutsch)", "is_tonal": False, "category": "world"},
    {"code": "ara", "name": "Arabic (العربية)", "is_tonal": False, "category": "world"},
    {"code": "por", "name": "Portuguese (Português)", "is_tonal": False, "category": "world"},
    {"code": "zho", "name": "Chinese Mandarin (中文)", "is_tonal": True, "category": "world"},
    {"code": "jpn", "name": "Japanese (日本語)", "is_tonal": False, "category": "world"},
]

FALLBACK_MODEL = "gemini-2.5-flash"
RETRYABLE_STATUS_CODES = {429, 503}
# Translation is an interactive action.  Long retry chains make a temporarily
# unavailable model feel like the application has frozen, and the fallback is
# more useful than a fourth or fifth retry of the same model.
MAX_RETRIES = 2
BASE_BACKOFF_SECONDS = 0.25
MAX_BACKOFF_SECONDS = 1.0
# The translation schema carries linguistic notes and examples.  1,024 tokens
# can cut the JSON off mid-string, which makes an otherwise good translation
# impossible to parse.
MAX_OUTPUT_TOKENS = 2048

_session: Optional[requests.Session] = None


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=10,
            pool_maxsize=20,
            max_retries=0,
        )
        _session.mount("https://", adapter)
        _session.mount("http://", adapter)
    return _session


class GeminiTranslationError(Exception):
    def __init__(self, code: str, message: str, details: Optional[Dict[str, Any]] = None):
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class GeminiTranslationService:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        if api_key is not None:
            self.api_key = api_key.strip()
        else:
            self.api_key = (getattr(settings, "GEMINI_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")).strip()

        if model is not None:
            raw_model = model.strip()
        else:
            raw_model = getattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite") or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.model = normalize_model_name(raw_model)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    @property
    def masked_api_key(self) -> str:
        if not self.api_key:
            return ""
        if len(self.api_key) <= 8:
            return "••••••••"
        return f"{self.api_key[:6]}...{self.api_key[-4:]}"

    def get_status(self) -> Dict[str, Any]:
        return {
            "configured": self.is_configured,
            "masked_key": self.masked_api_key,
            "current_model": self.model,
            "available_models": AVAILABLE_MODELS,
            "supported_languages": SUPPORTED_LANGUAGES,
        }

    def _make_streaming_request(
        self,
        url: str,
        payload: Dict[str, Any],
        key: str,
        timeout: int,
        model: str,
    ) -> Iterator[Dict[str, Any]]:
        session = _get_session()
        last_error = None
        for attempt in range(MAX_RETRIES):
            try:
                request_started_at = time.monotonic()
                response = session.post(
                    url,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "text/event-stream",
                    },
                    json=payload,
                    timeout=timeout,
                    stream=True,
                )
            except requests.exceptions.Timeout:
                last_error = "timeout"
                if attempt < MAX_RETRIES - 1:
                    sleep_time = min(BASE_BACKOFF_SECONDS * (2 ** attempt), MAX_BACKOFF_SECONDS)
                    sleep_time += random.uniform(0, sleep_time * 0.25)
                    time.sleep(sleep_time)
                    continue
                raise GeminiTranslationError(
                    code="REQUEST_TIMEOUT",
                    message=f"Request to Gemini API timed out after {timeout} seconds.",
                )
            except requests.exceptions.RequestException as e:
                last_error = str(e)
                if attempt < MAX_RETRIES - 1:
                    sleep_time = min(BASE_BACKOFF_SECONDS * (2 ** attempt), MAX_BACKOFF_SECONDS)
                    sleep_time += random.uniform(0, sleep_time * 0.25)
                    time.sleep(sleep_time)
                    continue
                raise GeminiTranslationError(
                    code="NETWORK_ERROR",
                    message=f"Network error while calling Gemini API: {last_error}",
                )

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < MAX_RETRIES - 1:
                sleep_time = min(BASE_BACKOFF_SECONDS * (2 ** attempt), MAX_BACKOFF_SECONDS)
                sleep_time += random.uniform(0, sleep_time * 0.25)
                time.sleep(sleep_time)
                continue

            if response.status_code != 200:
                self._handle_http_error(response)

            ttft_recorded = False
            start_time = request_started_at
            ttft_ms = 0
            non_sse_lines = []

            # Gemini JSON/SSE payloads are UTF-8.  Do not let requests infer a
            # legacy single-byte encoding from an absent or altered charset:
            # that is how "Ẹ kú àbọ̀" becomes "áº¸ kÃº Ã bá»Ì".
            for line in response.iter_lines(decode_unicode=False):
                if not line:
                    continue
                if isinstance(line, bytes):
                    line = line.decode("utf-8", errors="replace")
                if line.startswith("data:"):
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        logger.warning("Ignoring malformed Gemini SSE chunk for model=%s", model)
                        continue
                    if not ttft_recorded:
                        ttft_ms = round((time.monotonic() - start_time) * 1000)
                        ttft_recorded = True
                    yield chunk
                else:
                    # streamGenerateContent without alt=sse returns a regular
                    # JSON array.  Keep accepting it so a proxy that strips the
                    # query parameter cannot turn a successful response into an
                    # apparently empty one.
                    non_sse_lines.append(line)

            if non_sse_lines:
                try:
                    body = json.loads("\n".join(non_sse_lines))
                    chunks = body if isinstance(body, list) else [body]
                    if not ttft_recorded:
                        ttft_ms = round((time.monotonic() - start_time) * 1000)
                        ttft_recorded = True
                    for chunk in chunks:
                        if isinstance(chunk, dict):
                            yield chunk
                except json.JSONDecodeError:
                    logger.warning("Gemini returned a non-SSE response that was not valid JSON for model=%s", model)

            total_ms = round((time.monotonic() - start_time) * 1000)
            logger.info(
                "Gemini streaming complete: model=%s ttft_ms=%s total_ms=%s",
                model,
                ttft_ms,
                total_ms,
            )
            return

        raise GeminiTranslationError(
            code="SERVICE_UNAVAILABLE",
            message="Gemini API service unavailable after retries.",
            details={"last_error": last_error, "model": model},
        )

    def _execute_streaming_with_fallback(
        self,
        make_payload_fn,
        key: str,
        primary_model: str,
        timeout: int,
        allow_fallback: bool = True,
    ) -> Dict[str, Any]:
        def try_model(model: str) -> Dict[str, Any]:
            # alt=sse is required for REST streaming.  Without it Gemini can
            # return a JSON array, which the previous client silently ignored.
            url = f"{GEMINI_API_BASE_URL}/{model}:streamGenerateContent?alt=sse&key={key}"
            payload = make_payload_fn(model)
            start_time = time.time()
            raw_text_parts = []
            ttft_ms = 0
            first_chunk = True

            for chunk in self._make_streaming_request(url, payload, key, timeout, model):
                if first_chunk:
                    ttft_ms = round((time.time() - start_time) * 1000)
                    first_chunk = False
                candidates = chunk.get("candidates", [])
                if candidates:
                    for part in candidates[0].get("content", {}).get("parts", []):
                        text = part.get("text", "")
                        if text:
                            raw_text_parts.append(text)

            total_ms = round((time.time() - start_time) * 1000)
            raw_text = "".join(raw_text_parts).strip()

            if not raw_text:
                raise GeminiTranslationError(
                    code="EMPTY_RESPONSE",
                    message="Gemini API returned empty response.",
                    details={
                        "model": model,
                        "hint": "The model returned no text candidate. Check safety settings, model availability, and API quota.",
                    },
                )

            return {
                "raw_text": raw_text,
                "latency_ms": total_ms,
                "ttft_ms": ttft_ms,
                "model": model,
            }

        try:
            return try_model(primary_model)
        except GeminiTranslationError as primary_error:
            if allow_fallback and primary_model != FALLBACK_MODEL:
                fallback_model = normalize_model_name(FALLBACK_MODEL)
                if fallback_model != primary_model:
                    try:
                        return try_model(fallback_model)
                    except GeminiTranslationError as fallback_error:
                        raise GeminiTranslationError(
                            code=fallback_error.code,
                            message=f"Primary model ({primary_model}) and fallback model ({fallback_model}) both failed. Last error: {fallback_error.message}",
                            details={
                                "primary_error": primary_error.details,
                                "fallback_error": fallback_error.details,
                            },
                        )
            raise

    def test_connection(self, api_key: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
        key = api_key.strip() if api_key is not None else self.api_key
        if not key:
            raise GeminiTranslationError(
                code="API_KEY_MISSING",
                message="No Gemini API key provided. Please add GEMINI_API_KEY to your .env file or enter it in the API key field.",
            )

        primary_model = normalize_model_name(model if model is not None else self.model)

        def make_payload(m: str) -> Dict[str, Any]:
            return {
                "contents": [
                    {
                        "parts": [
                            {"text": "Respond with a single JSON object: {\"status\": \"connected\", \"model\": \"" + m + "\"}"}
                        ]
                    }
                ],
                "generationConfig": {
                    "temperature": 0.0,
                    "responseMimeType": "application/json",
                    "maxOutputTokens": 128,
                },
            }

        result = self._execute_streaming_with_fallback(make_payload, key, primary_model, timeout=12)

        try:
            parsed = json.loads(result["raw_text"])
            return {
                "success": True,
                "status": "connected",
                "latency_ms": result["latency_ms"],
                "ttft_ms": result["ttft_ms"],
                "model": result["model"],
                "gemini_response": parsed,
                "message": f"Successfully connected to Gemini API ({result['model']}) in {result['latency_ms']}ms (TTFT: {result['ttft_ms']}ms)!",
            }
        except Exception:
            return {
                "success": True,
                "status": "connected",
                "latency_ms": result["latency_ms"],
                "ttft_ms": result["ttft_ms"],
                "model": result["model"],
                "message": f"Successfully connected to Gemini API ({result['model']}) in {result['latency_ms']}ms (TTFT: {result['ttft_ms']}ms)!",
            }

    def translate(
        self,
        text: str,
        target_language: str,
        source_language: str = "auto",
        tone_style: str = "standard",
        model: Optional[str] = None,
        custom_api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_text = (text or "").strip()
        if not clean_text:
            raise GeminiTranslationError(
                code="EMPTY_INPUT",
                message="Please provide text to translate.",
            )

        key = (custom_api_key.strip() if custom_api_key is not None else self.api_key).strip()
        if not key:
            raise GeminiTranslationError(
                code="API_KEY_MISSING",
                message="Gemini API key is not configured. Add GEMINI_API_KEY to your .env file or enter your key in the form.",
            )

        primary_model = normalize_model_name(model if model is not None else self.model)

        prompt = self._build_prompt(
            text=clean_text,
            source_language=source_language,
            target_language=target_language,
            tone_style=tone_style,
        )

        system_instruction = (
            "You are an expert translator for African and world languages. "
            "Preserve tone marks and diacritics exactly. Translate only the supplied input; "
            "do not add greetings, explanations, clauses, or extra context. Return only valid JSON."
        )

        def make_payload(m: str) -> Dict[str, Any]:
            return {
                "systemInstruction": {
                    "parts": [{"text": system_instruction}]
                },
                "contents": [
                    {
                        "parts": [{"text": prompt}]
                    }
                ],
                "generationConfig": {
                    "temperature": 0.0,
                    "responseMimeType": "application/json",
                    # A bare object schema permits `{}`. Require the fields
                    # that the results panel needs so an empty model response
                    # cannot masquerade as a successful translation.
                    "responseJsonSchema": {
                        "type": "object",
                        "properties": {
                            "source_text": {"type": "string"},
                            "source_language": {"type": "string"},
                            "source_language_code": {"type": "string"},
                            "target_text": {"type": "string"},
                            "target_language": {"type": "string"},
                            "target_language_code": {"type": "string"},
                        },
                        "required": ["target_text"],
                    },
                    "maxOutputTokens": MAX_OUTPUT_TOKENS,
                },
            }

        parse_error = None
        for attempt in range(2):
            result = self._execute_streaming_with_fallback(make_payload, key, primary_model, timeout=25)
            try:
                parsed_result = self._parse_json_response(result["raw_text"])
                if not isinstance(parsed_result.get("target_text"), str) or not parsed_result["target_text"].strip():
                    raise ValueError("Gemini response did not include a non-empty target_text")
                break
            except (json.JSONDecodeError, ValueError) as exc:
                parse_error = exc
                logger.warning(
                    "Gemini returned an invalid translation response on attempt %s: %s",
                    attempt + 1,
                    exc,
                )
        else:
            raise GeminiTranslationError(
                code="INVALID_MODEL_RESPONSE",
                message="The translation provider returned an incomplete response. Please try again.",
            ) from parse_error

        parsed_result["metadata"] = {
            "model_used": result["model"],
            "latency_ms": result["latency_ms"],
            "ttft_ms": result["ttft_ms"],
            "tone_style": tone_style,
            "source_query": clean_text,
            "timestamp": time.time(),
        }

        return parsed_result

    def explain_for_learner(self, text: str, language: str, meaning: str = "", context: str = "") -> Dict[str, Any]:
        """Give a learner a concise, practical explanation of a vocabulary word."""
        clean_text = (text or "").strip()
        if not clean_text:
            raise GeminiTranslationError(code="EMPTY_INPUT", message="There is no exercise text to explain.")
        if not self.api_key:
            raise GeminiTranslationError(code="API_KEY_MISSING", message="Gemini help is not configured.")

        prompt = f'''Explain this {language} word for a beginner in compact JSON only.
word: {clean_text}
English: {meaning}
Lesson context: {context}
Schema: {{"meaning":"","part_of_speech":"","usage":"","pronunciation":"","ipa":"","examples":[{{"target":"","english":""}}]}}
State the word's part of speech (for example noun, verb, adjective, or phrase).
Give a clear, learner-friendly pronunciation guide in pronunciation and IPA when reliable.
Give exactly one natural sentence that uses the word in examples, with its English translation.
Preserve accents and tone marks. Do not repeat the word just to fill the response.'''

        # The lesson UI needs the whole small JSON object before it can render
        # it. A standard generateContent request avoids SSE framing and the
        # pointless wait for a stream to finish before sending that object on.
        url = f"{GEMINI_API_BASE_URL}/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "maxOutputTokens": 320,
            },
        }
        timeout = int(getattr(settings, "GEMINI_COURSE_HELP_TIMEOUT_SECONDS", 20))
        try:
            response = _get_session().post(
                url,
                headers={"Content-Type": "application/json"},
                json=payload,
                timeout=(3, timeout),
            )
        except requests.exceptions.Timeout as exc:
            raise GeminiTranslationError(
                code="REQUEST_TIMEOUT",
                message="Gemini is taking longer than expected. Please try again.",
            ) from exc
        except requests.exceptions.RequestException as exc:
            raise GeminiTranslationError(code="NETWORK_ERROR", message="Could not reach Gemini. Please try again.") from exc
        if response.status_code != 200:
            self._handle_http_error(response)
        try:
            parts = response.json()["candidates"][0]["content"]["parts"]
            raw_text = "".join(part.get("text", "") for part in parts)
            parsed = self._parse_json_response(raw_text)
        except (ValueError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise GeminiTranslationError(
                code="INVALID_MODEL_RESPONSE",
                message="Gemini returned an unusable learning explanation. Please try again.",
            ) from exc
        try:
            examples = parsed.get("examples", [])
        except AttributeError as exc:
            raise GeminiTranslationError(code="INVALID_MODEL_RESPONSE", message="Gemini returned an unusable learning explanation.") from exc
        return {
            "meaning": str(parsed.get("meaning", "")).strip(),
            "part_of_speech": str(parsed.get("part_of_speech", "")).strip(),
            "usage": str(parsed.get("usage", "")).strip(),
            "pronunciation": str(parsed.get("pronunciation", "")).strip(),
            "ipa": str(parsed.get("ipa", "")).strip(),
            "examples": examples if isinstance(examples, list) else [],
            "metadata": {"model_used": self.model},
        }

    def _build_prompt(self, text: str, source_language: str, target_language: str, tone_style: str) -> str:
        return f"""Translate the following text into {target_language}.
Source Language: {source_language} (if 'auto', detect accurately).
Target Language: {target_language}.
Tone/Style: {tone_style}.

Input Text:
\"\"\"{text}\"\"\"

Translate the input only. Preserve its meaning, person, number, tense, and level of formality.
Do not expand a word or short phrase into a full sentence. Put the translation itself in target_text;
put any explanation only in the note fields.

Return ONLY a single valid JSON object with this schema:
{{
  "source_text": string,
  "source_language": string,
  "source_language_code": string,
  "target_text": string,
  "target_language": string,
  "target_language_code": string,
  "phonetic": string,
  "ipa": string,
  "part_of_speech": string,
  "literal_meaning": string,
  "tone_guide": string,
  "grammatical_notes": string,
  "cultural_notes": string,
  "vocabulary_breakdown": [{{"source_token": string, "target_token": string, "pos": string, "meaning": string}}],
  "example_sentences": [{{"source": string, "target": string}}],
  "alternative_translations": [{{"text": string, "context": string}}]
}}"""

    def _parse_json_response(self, raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
            cleaned = cleaned.strip()

        match = re.search(r"(\{.*\})", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(1)

        return json.loads(cleaned)

    def _handle_http_error(self, response: requests.Response):
        status = response.status_code
        try:
            err_data = response.json().get("error", {})
            err_msg = err_data.get("message", response.text)
            err_status = err_data.get("status", "")
        except Exception:
            err_msg = response.text
            err_status = ""

        if status == 400:
            if "API_KEY_INVALID" in err_msg or "API key not valid" in err_msg:
                raise GeminiTranslationError(
                    code="API_KEY_INVALID",
                    message="The provided Gemini API key is invalid. Please verify the key from Google AI Studio.",
                    details={"http_status": status, "raw": err_msg},
                )
            raise GeminiTranslationError(
                code="BAD_REQUEST",
                message=f"Gemini API request error: {err_msg}",
                details={"http_status": status, "raw": err_msg},
            )
        elif status == 403:
            raise GeminiTranslationError(
                code="PERMISSION_DENIED",
                message="Gemini API permission denied. Ensure Generative Language API is enabled on your Google Cloud / AI Studio project.",
                details={"http_status": status, "raw": err_msg},
            )
        elif status == 429:
            raise GeminiTranslationError(
                code="RATE_LIMIT_EXCEEDED",
                message="Gemini API quota or rate limit exceeded. Please wait a moment and try again.",
                details={"http_status": status, "raw": err_msg},
            )
        else:
            raise GeminiTranslationError(
                code=f"HTTP_{status}",
                message=f"Gemini API returned error ({status}): {err_msg}",
                details={"http_status": status, "raw": err_msg, "error_status": err_status},
            )

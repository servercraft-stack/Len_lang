import json
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from .services import GeminiPronunciationService, PronunciationServiceError


def evaluation_payload():
    return {
        "heard_transcription": "Ẹ káàárọ̀",
        "is_acceptable": True,
        "confidence": "high",
        "pronunciation_feedback": {
            "overall_assessment": "Clear and easy to understand.",
            "tone_and_pitch_notes": "Your tone pattern was close to the target.",
            "vowel_and_consonant_notes": "Keep the final vowel relaxed.",
            "actionable_tip": "Say it slowly once, then repeat at natural speed.",
        },
    }


class PronunciationEvaluationAPITests(APITestCase):
    url = "/api/pronunciation/evaluate/"

    def upload(self, content_type="audio/webm", data=b"audio-bytes", **fields):
        audio = SimpleUploadedFile("recording.webm", data, content_type=content_type)
        payload = {"audio": audio, "language": "Yoruba", "target_word": "Ẹ káàárọ̀"}
        payload.update(fields)
        return self.client.post(self.url, payload, format="multipart")

    def test_missing_audio_is_rejected(self):
        response = self.client.post(self.url, {"language": "Yoruba", "target_word": "Ẹ káàárọ̀"}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertIn("audio", response.data)

    def test_disallowed_mime_type_is_rejected(self):
        response = self.upload(content_type="text/plain")
        self.assertEqual(response.status_code, 400)
        self.assertIn("audio", response.data)

    @override_settings(PRONUNCIATION_AUDIO_MAX_BYTES=5)
    def test_oversized_audio_is_rejected(self):
        response = self.upload(data=b"123456")
        self.assertEqual(response.status_code, 400)
        self.assertIn("audio", response.data)

    @patch("apps.pronunciation.views.GeminiPronunciationService.evaluate")
    def test_webm_codec_parameter_is_normalized(self, evaluate):
        evaluate.return_value = evaluation_payload()
        response = self.upload(content_type="audio/webm;codecs=opus")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["confidence"], "high")
        self.assertEqual(evaluate.call_args.kwargs["mime_type"], "audio/webm")
        self.assertEqual(response.data["pronunciation_feedback"]["actionable_tip"], evaluation_payload()["pronunciation_feedback"]["actionable_tip"])

    @patch("apps.pronunciation.views.GeminiPronunciationService.evaluate")
    def test_upstream_service_failure_is_safe(self, evaluate):
        evaluate.side_effect = PronunciationServiceError("GEMINI_UNAVAILABLE", "Pronunciation checking is temporarily unavailable. Please try again.", 503)
        response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "GEMINI_UNAVAILABLE")


class GeminiPronunciationServiceTests(APITestCase):
    @override_settings(GEMINI_API_KEY="test-key", GEMINI_PRONUNCIATION_MODEL="gemini-3.5-flash-lite")
    @patch("apps.pronunciation.services.types")
    @patch("apps.pronunciation.services.genai")
    def test_uses_inline_audio_and_parses_structured_feedback(self, genai, types):
        client = MagicMock()
        response = MagicMock()
        response.text = json.dumps(evaluation_payload())
        client.models.generate_content.return_value = response
        genai.Client.return_value = client
        result = GeminiPronunciationService().evaluate(
            audio_bytes=b"recording",
            mime_type="audio/webm",
            language="Yoruba",
            target_word="Ẹ káàárọ̀",
            meaning="Good morning",
        )
        self.assertEqual(result, evaluation_payload())
        genai.Client.assert_called_once_with(api_key="test-key")
        self.assertEqual(client.models.generate_content.call_args.kwargs["model"], "gemini-3.5-flash-lite")
        types.Part.from_bytes.assert_called_once_with(data=b"recording", mime_type="audio/webm")

    @override_settings(GEMINI_API_KEY="test-key")
    @patch("apps.pronunciation.services.types")
    @patch("apps.pronunciation.services.genai")
    def test_retries_transient_gemini_failure(self, genai, types):
        client = MagicMock()
        transient = type("ServiceUnavailable", (Exception,), {"status_code": 503})()
        response = MagicMock()
        response.text = json.dumps(evaluation_payload())
        client.models.generate_content.side_effect = [transient, response]
        genai.Client.return_value = client
        sleep = MagicMock()
        result = GeminiPronunciationService(sleep=sleep).evaluate(b"recording", "audio/webm", "Yoruba", "Ẹ káàárọ̀")
        self.assertEqual(result["heard_transcription"], "Ẹ káàárọ̀")
        self.assertEqual(client.models.generate_content.call_count, 2)
        sleep.assert_called_once_with(0.25)

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_PRONUNCIATION_MODEL="gemini-2.5-flash")
    @patch("apps.pronunciation.services.types")
    @patch("apps.pronunciation.services.genai")
    def test_replaces_retired_default_model(self, genai, types):
        client = MagicMock()
        response = MagicMock()
        response.text = json.dumps(evaluation_payload())
        client.models.generate_content.return_value = response
        genai.Client.return_value = client
        GeminiPronunciationService().evaluate(b"recording", "audio/webm", "Yoruba", "Ẹ káàárọ̀")
        self.assertEqual(client.models.generate_content.call_args.kwargs["model"], "gemini-3.5-flash-lite")

    @override_settings(GEMINI_API_KEY="test-key")
    @patch("apps.pronunciation.services.types")
    @patch("apps.pronunciation.services.genai")
    def test_unrecoverable_gemini_failure_is_controlled(self, genai, types):
        client = MagicMock()
        client.models.generate_content.side_effect = ValueError("invalid request")
        genai.Client.return_value = client
        with self.assertRaises(PronunciationServiceError) as raised:
            GeminiPronunciationService(sleep=MagicMock()).evaluate(b"recording", "audio/webm", "Yoruba", "Ẹ káàárọ̀")
        self.assertEqual(raised.exception.http_status, 502)
        self.assertEqual(raised.exception.code, "GEMINI_FAILURE")

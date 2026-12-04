import json

from unittest.mock import MagicMock, patch, PropertyMock
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.languages.models import Language
from apps.lexicon.models import Lexeme, Translation
from apps.translation.services.gemini_client import (
    GeminiTranslationError,
    GeminiTranslationService,
    _get_session,
)
from apps.translation.services.yarngpt_speech import YarnGPTSpeechService


class GeminiTranslationServiceTests(TestCase):
    def test_service_initialization_empty_key(self):
        service = GeminiTranslationService(api_key="")
        self.assertFalse(service.is_configured)
        self.assertEqual(service.masked_api_key, "")

    def test_service_masked_key(self):
        service = GeminiTranslationService(api_key="AIzaSy1234567890abcdef")
        self.assertTrue(service.is_configured)
        self.assertEqual(service.masked_api_key, "AIzaSy...cdef")

    def test_empty_text_raises_error(self):
        service = GeminiTranslationService(api_key="fake-key")
        with self.assertRaises(GeminiTranslationError) as ctx:
            service.translate(text="", target_language="yor")
        self.assertEqual(ctx.exception.code, "EMPTY_INPUT")

    def test_missing_key_raises_error(self):
        service = GeminiTranslationService(api_key="")
        with self.assertRaises(GeminiTranslationError) as ctx:
            service.translate(text="Hello", target_language="yor")
        self.assertEqual(ctx.exception.code, "API_KEY_MISSING")

    @patch.object(GeminiTranslationService, "_execute_streaming_with_fallback")
    def test_malformed_model_json_is_a_controlled_error(self, mock_execute):
        mock_execute.return_value = {
            "raw_text": '{"target_text": "broken",}',
            "model": "gemini-3.5-flash-lite",
            "latency_ms": 1,
            "ttft_ms": 1,
        }

        with self.assertRaises(GeminiTranslationError) as ctx:
            GeminiTranslationService(api_key="test-api-key").translate("Hello", "yor")

        self.assertEqual(ctx.exception.code, "INVALID_MODEL_RESPONSE")

    @patch.object(_get_session(), "post")
    def test_translate_success_with_markdown_wrap(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.iter_lines.return_value = [
            'data: {"candidates": [{"content": {"parts": [{"text": "```json\\n{\\n  \\"source_text\\": \\"Good morning\\",\\n  \\"target_text\\": \\"Ẹ káàárọ̀\\",\\n  \\"source_language\\": \\"English\\",\\n  \\"target_language\\": \\"Yoruba\\",\\n  \\"phonetic\\": \\"eh KAH-ah-raw\\",\\n  \\"ipa\\": \\"/ɛ̄ káːrɔ̀/\\",\\n  \\"tone_guide\\": \\"High and Low tones\\",\\n  \\"part_of_speech\\": \\"phrase\\",\\n  \\"vocabulary_breakdown\\": [\\n    {\\n      \\"source_token\\": \\"morning\\",\\n      \\"target_token\\": \\"àárọ̀\\",\\n      \\"pos\\": \\"noun\\",\\n      \\"meaning\\": \\"morning\\"\\n    }\\n  ]\\n}\\n```"}]}}]}',
            'data: {"candidates": [{"content": {"parts": [{"text": ""}]}}]}',
        ]

        mock_post.return_value = mock_response

        service = GeminiTranslationService(api_key="test-api-key")
        result = service.translate(text="Good morning", target_language="yor")

        self.assertEqual(result["target_text"], "Ẹ káàárọ̀")
        self.assertEqual(result["target_language"], "Yoruba")
        self.assertEqual(result["phonetic"], "eh KAH-ah-raw")
        self.assertIn("metadata", result)
        self.assertEqual(result["metadata"]["model_used"], service.model)

    def test_deprecated_model_alias_redirects_to_38_flash(self):
        service = GeminiTranslationService(api_key="test-api-key", model="gemini-2.5-flash")
        self.assertEqual(service.model, "gemini-3.5-flash-lite")
        service_models_prefix = GeminiTranslationService(api_key="test-api-key", model="models/gemini-2.5-flash")
        self.assertEqual(service_models_prefix.model, "gemini-3.5-flash-lite")

    @patch.object(_get_session(), "post")
    def test_test_connection_success(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.iter_lines.return_value = [
            'data: {"candidates": [{"content": {"parts": [{"text": "{\\"status\\": \\"connected\\", \\"model\\": \\"gemini-3.8-flash\\"}"}]}}]}',
        ]

        mock_post.return_value = mock_response

        service = GeminiTranslationService(api_key="test-api-key")
        result = service.test_connection()
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "connected")

    @patch.object(_get_session(), "post")
    def test_translate_accepts_non_sse_json_response(self, mock_post):
        """A proxy may strip alt=sse; do not discard Gemini's JSON response."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.iter_lines.return_value = [
            '[{"candidates": [{"content": {"parts": [{"text": '
            '"{\\\"source_text\\\": \\\"Hello\\\", \\\"target_text\\\": \\\"Bawo\\\"}"}]}}]}]'
        ]
        mock_post.return_value = mock_response

        result = GeminiTranslationService(api_key="test-api-key").translate(
            text="Hello", target_language="yor"
        )

        self.assertEqual(result["target_text"], "Bawo")
        self.assertIn("alt=sse", mock_post.call_args.args[0])
        self.assertEqual(mock_post.call_args.kwargs["headers"]["Accept"], "text/event-stream")

    @patch.object(_get_session(), "post")
    def test_translate_decodes_utf8_stream_bytes(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        payload = {
            "candidates": [{"content": {"parts": [{"text": json.dumps({
                "source_text": "Welcome",
                "target_text": "Ẹ kú àbọ̀",
            }, ensure_ascii=False)}]}}]
        }
        mock_response.iter_lines.return_value = [
            f"data: {json.dumps(payload, ensure_ascii=False)}".encode("utf-8")
        ]
        mock_post.return_value = mock_response

        result = GeminiTranslationService(api_key="test-api-key").translate(
            text="Welcome", target_language="yor"
        )

        self.assertEqual(result["target_text"], "Ẹ kú àbọ̀")

    @patch.object(_get_session(), "post")
    def test_invalid_api_key_error(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "error": {
                "message": "API key not valid. Please pass a valid API key.",
                "status": "INVALID_ARGUMENT",
            }
        }
        mock_post.return_value = mock_response

        service = GeminiTranslationService(api_key="bad-key")
        with self.assertRaises(GeminiTranslationError) as ctx:
            service.translate(text="Hello", target_language="yor")
        self.assertEqual(ctx.exception.code, "API_KEY_INVALID")

    @patch.object(_get_session(), "post")
    def test_learner_explanation_includes_word_guide_fields(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": json.dumps({
                "meaning": "water",
                "part_of_speech": "noun",
                "usage": "Use it to refer to water.",
                "pronunciation": "Say oh-mee, with even tones.",
                "ipa": "/omi/",
                "examples": [{"target": "Mo mu omi.", "english": "I drink water."}],
            })}]}}]
        }
        mock_post.return_value = mock_response

        result = GeminiTranslationService(api_key="test-api-key").explain_for_learner(
            text="omi", language="Yoruba", meaning="water"
        )

        self.assertEqual(result["part_of_speech"], "noun")
        self.assertEqual(result["pronunciation"], "Say oh-mee, with even tones.")
        self.assertEqual(result["examples"][0]["target"], "Mo mu omi.")
        prompt = mock_post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("part of speech", prompt)
        self.assertIn("exactly one natural sentence", prompt)


class YarnGPTSpeechServiceTests(TestCase):
    @patch.dict("os.environ", {"YARNGPT_API_KEY": "sk_live_test-key"}, clear=False)
    def test_synthesize_accepts_environment_variable(self):
        with self.settings(YARNGPT_API_KEY=""):
            self.assertTrue(YarnGPTSpeechService().is_configured)

    @patch("apps.translation.services.yarngpt_speech.requests.get")
    @patch("apps.translation.services.yarngpt_speech.requests.post")
    def test_synthesize_sends_short_word_once_on_ticket_route(self, mock_post, mock_get):
        ticket_response = MagicMock(ok=True)
        ticket_response.json.return_value = {"stream_url": "/api/v1/tts/stream/test-ticket"}
        audio_response = MagicMock(ok=True, content=b"fake-mp3", headers={"Content-Type": "audio/mpeg"})
        mock_post.return_value = ticket_response
        mock_get.return_value = audio_response

        audio, content_type = YarnGPTSpeechService(api_key="test-yarn-key").synthesize("Báwo", "yor")

        self.assertEqual(audio, b"fake-mp3")
        self.assertEqual(content_type, "audio/mpeg")
        self.assertEqual(mock_post.call_args.kwargs["headers"]["Authorization"], "Bearer test-yarn-key")
        self.assertEqual(
            mock_post.call_args.kwargs["json"],
            {"text": "Báwo", "output_format": "mp3", "voice": "umar"},
        )
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://api.yarngpt.ai/api/v1/tts/prepare",
        )
        self.assertEqual(mock_get.call_args.args[0], "https://api.yarngpt.ai/api/v1/tts/stream/test-ticket")

    @patch("apps.translation.services.yarngpt_speech.requests.get")
    @patch("apps.translation.services.yarngpt_speech.requests.post")
    def test_synthesize_retries_short_word_with_punctuation_only(self, mock_post, mock_get):
        ticket_response = MagicMock(ok=False, status_code=422)
        ticket_response.json.return_value = {
            "error": {"code": "INPUT_TOO_SHORT", "message": "That is too short to process."}
        }
        audio_response = MagicMock(
            ok=True,
            content=b"short-word-mp3",
            headers={"Content-Type": "audio/mpeg"},
        )
        padded_ticket_response = MagicMock(ok=True)
        padded_ticket_response.json.return_value = {"stream_url": "/api/v1/tts/stream/short-word-ticket"}
        mock_post.side_effect = [ticket_response, padded_ticket_response]
        mock_get.return_value = audio_response

        audio, content_type = YarnGPTSpeechService(api_key="test-yarn-key").synthesize("Báwo", "yor")

        self.assertEqual((audio, content_type), (b"short-word-mp3", "audio/mpeg"))
        self.assertEqual(
            mock_post.call_args_list[1].args[0],
            "https://api.yarngpt.ai/api/v1/tts/prepare",
        )
        self.assertEqual(
            mock_post.call_args_list[1].kwargs["json"],
            {"text": "Báwo … … … … … … … … … …", "output_format": "mp3", "voice": "umar"},
        )
        self.assertEqual(mock_get.call_args.args[0], "https://api.yarngpt.ai/api/v1/tts/stream/short-word-ticket")


class TranslationAPITests(APITestCase):
    def test_status_endpoint(self):
        url = reverse("translation:api-status")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("configured", response.data)
        self.assertIn("available_models", response.data)
        self.assertIn("supported_languages", response.data)

    def test_languages_endpoint(self):
        # Create a database language
        Language.objects.create(code="yor", name="Yoruba", is_tonal=True, is_active=True)
        url = reverse("translation:api-languages")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        yoruba_entry = next((l for l in response.data if l["code"] == "yor"), None)
        self.assertIsNotNone(yoruba_entry)
        self.assertTrue(yoruba_entry["in_database"])

    @patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False)
    def test_translate_endpoint_missing_key(self):
        url = reverse("translation:api-translate")
        with self.settings(GEMINI_API_KEY=""):
            response = self.client.post(
                url,
                {"text": "Hello", "target_language": "yor"},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(response.data["code"], "API_KEY_MISSING")

    @patch.object(GeminiTranslationService, "translate")
    def test_translate_endpoint_success(self, mock_translate):
        mock_translate.return_value = {
            "source_text": "Water",
            "target_text": "Omi",
            "source_language": "English",
            "target_language": "Yoruba",
            "ipa": "/ōmī/",
            "part_of_speech": "noun",
        }

        url = reverse("translation:api-translate")
        response = self.client.post(
            url,
            {"text": "Water", "target_language": "yor", "api_key": "custom-key"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["target_text"], "Omi")

    @patch.object(YarnGPTSpeechService, "synthesize")
    def test_nigerian_speech_endpoint_returns_audio(self, mock_synthesize):
        mock_synthesize.return_value = (b"fake-mp3", "audio/mpeg")

        response = self.client.post(
            reverse("translation:api-speech"),
            {"text": "Ẹ kú àárọ̀", "language": "yor"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "audio/mpeg")
        self.assertEqual(response.content, b"fake-mp3")
        mock_synthesize.assert_called_once_with(text="Ẹ kú àárọ̀", language_code="yor")

    @patch.object(YarnGPTSpeechService, "synthesize")
    def test_nigerian_speech_endpoint_reports_invalid_provider_key(self, mock_synthesize):
        from apps.translation.services.yarngpt_speech import YarnGPTSpeechError

        mock_synthesize.side_effect = YarnGPTSpeechError(
            "YarnGPT rejected the server API key.",
            code="SPEECH_AUTH_FAILED",
            http_status=503,
        )

        response = self.client.post(
            reverse("translation:api-speech"),
            {"text": "Ẹ kú àárọ̀", "language": "yor"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data["code"], "SPEECH_AUTH_FAILED")

    def test_save_to_lexicon_endpoint(self):
        url = reverse("translation:api-save-to-lexicon")
        payload = {
            "source_text": "Water",
            "target_text": "Omi",
            "source_language_code": "eng",
            "target_language_code": "yor",
            "pos": "noun",
            "ipa": "/ōmī/",
            "note": "Essential liquid",
            "status": "draft",
        }

        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data["success"])

        # Check DB records
        source_lex = Lexeme.objects.get(text="Water")
        target_lex = Lexeme.objects.get(text="Omi")
        self.assertEqual(target_lex.pos, "noun")
        self.assertEqual(target_lex.ipa, "/ōmī/")

        # Verify translation link
        self.assertTrue(
            Translation.objects.filter(source=source_lex, target=target_lex).exists()
        )
        self.assertTrue(
            Translation.objects.filter(source=target_lex, target=source_lex).exists()
        )

    def test_frontend_studio_view(self):
        url = reverse("translation:studio")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "LenLang AI Studio")
        self.assertContains(response, "Gemini Translation Engine")

import logging
from django.http import HttpResponse
from django.shortcuts import render
from django.views.generic import View
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, OpenApiTypes, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.languages.models import Language
from apps.lexicon.models import Lexeme, Translation
from .serializers import (
    SaveToLexiconSerializer,
    TestConnectionSerializer,
    TranslationRequestSerializer,
    SpeechRequestSerializer,
)
from .services.gemini_client import (
    GeminiTranslationError,
    GeminiTranslationService,
    SUPPORTED_LANGUAGES,
)
from .services.yarngpt_speech import YarnGPTSpeechError, YarnGPTSpeechService

logger = logging.getLogger(__name__)


class TranslatorFrontendView(View):
    def get(self, request, *args, **kwargs):
        service = GeminiTranslationService()
        status_data = service.get_status()
        context = {
            "is_configured": status_data["configured"],
            "masked_key": status_data["masked_key"],
            "current_model": status_data["current_model"],
            "available_models": status_data["available_models"],
            "supported_languages": status_data["supported_languages"],
        }
        return render(request, "translation/translator.html", context)


class StatusAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Translation"],
        summary="Get translation service status",
        description=(
            "Returns the Gemini service configuration, the masked API key, the active model, "
            "the available models, and the supported languages."
        ),
        responses={
            200: inline_serializer(
                name="TranslationStatus",
                fields={
                    "configured": serializers.BooleanField(),
                    "masked_key": serializers.CharField(),
                    "current_model": serializers.CharField(),
                    "available_models": serializers.ListField(child=serializers.DictField()),
                    "supported_languages": serializers.ListField(child=serializers.DictField()),
                },
            ),
        },
    )
    def get(self, request):
        service = GeminiTranslationService()
        return Response(service.get_status())


class TestConnectionAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Translation"],
        summary="Test Gemini connection",
        description=(
            "Performs a lightweight Gemini request to verify that an API key and model work. "
            "The key can be supplied in the request body or via the `X-Gemini-API-Key` header."
        ),
        request=TestConnectionSerializer,
        responses={
            200: inline_serializer(
                name="TestConnectionResult",
                fields={
                    "success": serializers.BooleanField(),
                    "status": serializers.CharField(),
                    "model": serializers.CharField(),
                    "latency_ms": serializers.IntegerField(required=False),
                    "ttft_ms": serializers.IntegerField(required=False),
                    "message": serializers.CharField(),
                },
            ),
            400: OpenApiResponse(description="Invalid request payload or the connection could not be established."),
            500: OpenApiResponse(description="Unexpected server error while testing the connection."),
        },
    )
    def post(self, request):
        serializer = TestConnectionSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        api_key = serializer.validated_data.get("api_key") or request.headers.get("X-Gemini-API-Key")
        model = serializer.validated_data.get("model")

        service = GeminiTranslationService(api_key=api_key, model=model)
        try:
            result = service.test_connection(api_key=api_key, model=model)
            return Response(result, status=status.HTTP_200_OK)
        except GeminiTranslationError as e:
            return Response(
                {
                    "success": False,
                    "code": e.code,
                    "message": e.message,
                    "details": e.details,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Unexpected error testing Gemini connection")
            return Response(
                {
                    "success": False,
                    "code": "SERVER_ERROR",
                    "message": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class TranslateAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Translation"],
        summary="Translate text",
        description=(
            "Translates the supplied text into the target language using Gemini. The API key can "
            "be supplied in the request body or via the `X-Gemini-API-Key` header."
        ),
        request=TranslationRequestSerializer,
        responses={
            200: inline_serializer(
                name="TranslationResult",
                fields={
                    "source_text": serializers.CharField(),
                    "source_language": serializers.CharField(),
                    "source_language_code": serializers.CharField(),
                    "target_text": serializers.CharField(),
                    "target_language": serializers.CharField(),
                    "target_language_code": serializers.CharField(),
                    "metadata": serializers.DictField(),
                },
            ),
            400: OpenApiResponse(description="Invalid request payload or the provider rejected the request."),
            500: OpenApiResponse(description="Unexpected server error during translation."),
        },
        examples=[
            OpenApiExample(
                "Translate request",
                value={"text": "Good morning", "target_language": "yor", "tone_style": "standard"},
                request_only=True,
            )
        ],
    )
    def post(self, request):
        serializer = TranslationRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        validated = serializer.validated_data
        text = validated["text"]
        target_language = validated["target_language"]
        source_language = validated.get("source_language", "auto")
        tone_style = validated.get("tone_style", "standard")
        model = validated.get("model") or None
        api_key = validated.get("api_key") or request.headers.get("X-Gemini-API-Key") or None

        service = GeminiTranslationService(api_key=api_key, model=model)

        try:
            result = service.translate(
                text=text,
                target_language=target_language,
                source_language=source_language,
                tone_style=tone_style,
                model=model,
                custom_api_key=api_key,
            )
            return Response(result, status=status.HTTP_200_OK)
        except GeminiTranslationError as e:
            return Response(
                {
                    "success": False,
                    "code": e.code,
                    "message": e.message,
                    "details": e.details,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Unexpected error during translation")
            return Response(
                {
                    "success": False,
                    "code": "INTERNAL_TRANSLATION_ERROR",
                    "message": f"Unexpected error occurred: {str(e)}",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class NigerianSpeechAPIView(APIView):
    """Generate pronunciation audio without exposing the provider key to clients."""

    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Translation"],
        summary="Generate pronunciation speech",
        description=(
            "Synthesizes spoken pronunciation for the supplied text and returns an MP3 audio "
            "stream. The provider key is never exposed to the client."
        ),
        request=SpeechRequestSerializer,
        responses={
            200: OpenApiResponse(
                response=OpenApiTypes.BINARY,
                description="Pronunciation audio stream (audio/mpeg).",
            ),
            400: OpenApiResponse(description="Invalid request payload or speech synthesis failed."),
        },
    )
    def post(self, request):
        serializer = SpeechRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            audio, content_type = YarnGPTSpeechService().synthesize(
                text=serializer.validated_data["text"],
                language_code=serializer.validated_data["language"],
            )
        except YarnGPTSpeechError as error:
            return Response(
                {"success": False, "code": error.code, "message": str(error)},
                status=error.http_status,
            )

        response = HttpResponse(audio, content_type=content_type)
        response["Cache-Control"] = "private, max-age=86400"
        response["Content-Disposition"] = "inline; filename=pronunciation.mp3"
        return response


class LanguagesListAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Translation"],
        summary="List supported languages",
        description=(
            "Returns the languages supported by the translator, including tonal metadata, "
            "whether each language exists in the database, and its category."
        ),
        responses={
            200: inline_serializer(
                name="SupportedLanguage",
                many=True,
                fields={
                    "code": serializers.CharField(),
                    "name": serializers.CharField(),
                    "is_tonal": serializers.BooleanField(),
                    "in_database": serializers.BooleanField(),
                    "category": serializers.CharField(),
                },
            ),
        },
    )
    def get(self, request):
        db_languages = {l.code: l for l in Language.objects.all()}
        results = []
        for lang in SUPPORTED_LANGUAGES:
            code = lang["code"]
            db_match = db_languages.get(code)
            results.append({
                "code": code,
                "name": lang["name"],
                "is_tonal": lang.get("is_tonal", False) or (db_match.is_tonal if db_match else False),
                "in_database": db_match is not None,
                "category": lang.get("category", "world"),
            })

        for code, db_lang in db_languages.items():
            if not any(r["code"] == code for r in results):
                results.append({
                    "code": code,
                    "name": db_lang.name,
                    "is_tonal": db_lang.is_tonal,
                    "in_database": True,
                    "category": "database",
                })

        return Response(results)


class SaveToLexiconAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Translation"],
        summary="Save a translation to the lexicon",
        description=(
            "Persists a source and target lexeme plus their linked translations. "
            "Returns 201 when new lexemes were created, otherwise 200."
        ),
        request=SaveToLexiconSerializer,
        responses={
            200: OpenApiResponse(description="The lexemes already existed and the translation link was updated."),
            201: OpenApiResponse(description="New lexemes were created and linked."),
            400: OpenApiResponse(description="Invalid request payload."),
        },
    )
    def post(self, request):
        serializer = SaveToLexiconSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        source_code = data["source_language_code"].lower()
        target_code = data["target_language_code"].lower()

        def get_or_create_language(code: str):
            tonal_codes = {"yor", "ibo", "hau", "zul", "zho"}
            names = {
                "yor": "Yoruba",
                "ibo": "Igbo",
                "hau": "Hausa",
                "swa": "Swahili",
                "eng": "English",
                "fra": "French",
                "spa": "Spanish",
                "deu": "German",
                "ara": "Arabic",
            }
            lang, _ = Language.objects.get_or_create(
                code=code,
                defaults={
                    "name": names.get(code, code.upper()),
                    "is_tonal": code in tonal_codes,
                    "is_active": True,
                },
            )
            return lang

        source_lang = get_or_create_language(source_code)
        target_lang = get_or_create_language(target_code)

        target_status = data.get("status", Lexeme.Status.DRAFT)

        target_lexeme, target_created = Lexeme.objects.get_or_create(
            language=target_lang,
            text=data["target_text"].strip(),
            defaults={
                "pos": data.get("pos", ""),
                "ipa": data.get("ipa", ""),
                "note": data.get("note", ""),
                "status": target_status,
            },
        )

        source_lexeme, source_created = Lexeme.objects.get_or_create(
            language=source_lang,
            text=data["source_text"].strip(),
            defaults={
                "pos": data.get("pos", ""),
                "status": target_status,
            },
        )

        translation_forward, created_fwd = Translation.objects.get_or_create(
            source=source_lexeme,
            target=target_lexeme,
        )
        translation_reverse, created_rev = Translation.objects.get_or_create(
            source=target_lexeme,
            target=source_lexeme,
        )

        return Response(
            {
                "success": True,
                "message": f"Successfully saved '{target_lexeme.text}' to Lexicon!",
                "source_lexeme": {
                    "id": source_lexeme.id,
                    "text": source_lexeme.text,
                    "language": source_lang.code,
                    "created": source_created,
                },
                "target_lexeme": {
                    "id": target_lexeme.id,
                    "text": target_lexeme.text,
                    "language": target_lang.code,
                    "status": target_lexeme.status,
                    "created": target_created,
                },
                "translations_linked": True,
            },
            status=status.HTTP_201_CREATED if (target_created or source_created) else status.HTTP_200_OK,
        )

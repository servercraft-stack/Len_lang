from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import PronunciationEvaluationSerializer
from .services import GeminiPronunciationService, PronunciationServiceError


class PronunciationEvaluationAPIView(APIView):
    parser_classes = [MultiPartParser]
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Pronunciation"],
        summary="Evaluate a learner pronunciation recording",
        request=PronunciationEvaluationSerializer,
        responses={
            200: OpenApiResponse(description="Structured pronunciation coaching feedback."),
            400: OpenApiResponse(description="Invalid audio upload or request metadata."),
            502: OpenApiResponse(description="Gemini returned an unusable response."),
            503: OpenApiResponse(description="Gemini is temporarily unavailable."),
        },
    )
    def post(self, request):
        serializer = PronunciationEvaluationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        audio = data["audio"]
        try:
            result = GeminiPronunciationService().evaluate(
                audio_bytes=audio.read(),
                mime_type=audio.normalized_mime_type,
                language=data["language"],
                target_word=data["target_word"],
                meaning=data["meaning"],
                phonetic_hint=data["phonetic_hint"],
            )
        except PronunciationServiceError as error:
            return Response({"code": error.code, "message": error.message}, status=error.http_status)
        return Response(result, status=status.HTTP_200_OK)

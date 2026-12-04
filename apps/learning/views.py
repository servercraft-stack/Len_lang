from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.lexicon.serializers import LexemeSerializer
from apps.lexicon.views import published_lexemes

from .models import ReviewLog, UserLexemeProgress
from .serializers import ReviewSubmitSerializer
from .services import srs


class DueReviewsView(APIView):
    """GET /api/v1/reviews/due/?language=yor&limit=20 -> words the learner should review today."""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Learning"],
        summary="List due reviews",
        description=(
            "Returns the published lexemes the authenticated learner should review today, "
            "ordered by their next due date."
        ),
        parameters=[
            OpenApiParameter(name="language", description="Filter by language code (e.g. 'yor').", required=False, type=str),
            OpenApiParameter(name="limit", description="Maximum number of items to return (1-100, default 20).", required=False, type=int),
        ],
        responses={
            200: LexemeSerializer(many=True),
            401: OpenApiResponse(description="Access token is missing or invalid."),
        },
    )
    def get(self, request):
        limit = min(int(request.query_params.get("limit", 20)), 100)
        due = UserLexemeProgress.objects.filter(user=request.user, due_date__lte=timezone.localdate())
        if language := request.query_params.get("language"):
            due = due.filter(lexeme__language__code=language)
        ids = list(due.order_by("due_date").values_list("lexeme_id", flat=True)[:limit])
        lexemes = {l.id: l for l in published_lexemes().filter(id__in=ids)}
        data = LexemeSerializer([lexemes[i] for i in ids if i in lexemes], many=True, context={"request": request}).data
        return Response(data)


class NewWordsView(APIView):
    """GET /api/v1/reviews/new/?language=yor&limit=10 -> published words the learner hasn't started yet."""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Learning"],
        summary="List new words",
        description=(
            "Returns published lexemes the authenticated learner has not studied yet, "
            "so the learner can introduce fresh vocabulary."
        ),
        parameters=[
            OpenApiParameter(name="language", description="Filter by language code (e.g. 'yor').", required=False, type=str),
            OpenApiParameter(name="limit", description="Maximum number of items to return (1-50, default 10).", required=False, type=int),
        ],
        responses={
            200: LexemeSerializer(many=True),
            401: OpenApiResponse(description="Access token is missing or invalid."),
        },
    )
    def get(self, request):
        limit = min(int(request.query_params.get("limit", 10)), 50)
        seen = UserLexemeProgress.objects.filter(user=request.user).values("lexeme_id")
        qs = published_lexemes().exclude(id__in=seen)
        if language := request.query_params.get("language"):
            qs = qs.filter(language__code=language)
        return Response(LexemeSerializer(qs[:limit], many=True, context={"request": request}).data)


class SubmitReviewView(APIView):
    """POST /api/v1/reviews/  {"lexeme": 12, "quality": 4}"""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Learning"],
        summary="Submit a review",
        description=(
            "Records a spaced-repetition review for a published lexeme. The quality score "
            "(0-5) drives the SRS schedule and the next due date is returned."
        ),
        request=ReviewSubmitSerializer,
        responses={
            200: OpenApiResponse(description="Review recorded. Response includes the next due date and interval."),
            400: OpenApiResponse(description="Invalid lexeme or quality score."),
            401: OpenApiResponse(description="Access token is missing or invalid."),
        },
    )
    @transaction.atomic
    def post(self, request):
        ser = ReviewSubmitSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        lexeme, quality = ser.validated_data["lexeme"], ser.validated_data["quality"]

        progress, _ = UserLexemeProgress.objects.select_for_update().get_or_create(user=request.user, lexeme=lexeme)
        state = srs.SRSState(progress.ease, progress.interval_days, progress.repetitions)
        new_state, due = srs.review(state, quality, timezone.localdate())

        progress.ease, progress.interval_days = new_state.ease, new_state.interval
        progress.repetitions, progress.due_date = new_state.repetitions, due
        progress.last_reviewed = timezone.now()
        progress.save()
        ReviewLog.objects.create(user=request.user, lexeme=lexeme, quality=quality)

        return Response({"lexeme": lexeme.id, "next_due": due, "interval_days": new_state.interval})

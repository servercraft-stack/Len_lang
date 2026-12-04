from django.db.models import Prefetch, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import viewsets
from rest_framework.permissions import AllowAny

from .models import AudioRecording, Lexeme
from .serializers import LexemeSerializer
from .utils import strip_diacritics


def published_lexemes():
    """Base queryset shared by every learner-facing endpoint."""
    return (
        Lexeme.objects.filter(status=Lexeme.Status.PUBLISHED)
        .select_related("language")
        .prefetch_related(
            "translations_out__target",
            Prefetch("recordings", queryset=AudioRecording.objects.filter(is_approved=True), to_attr="approved_audio"),
        )
    )


@extend_schema_view(
    list=extend_schema(
        tags=["Lexicon"],
        summary="List published lexemes",
        description=(
            "Returns published lexemes. The optional `search` parameter matches the word with or "
            "without tone marks AND its translations, so 'ore', 'ọ̀rẹ́' and 'friend' all find "
            "the same entry."
        ),
        parameters=[
            OpenApiParameter(name="language", description="Filter by language code (e.g. 'yor').", required=False, type=str),
            OpenApiParameter(name="pos", description="Filter by part of speech (e.g. 'noun').", required=False, type=str),
            OpenApiParameter(name="search", description="Case-insensitive search across words and translations.", required=False, type=str),
        ],
    ),
    retrieve=extend_schema(
        tags=["Lexicon"],
        summary="Retrieve a published lexeme",
        description="Returns a single published lexeme by its primary key.",
    ),
)
class LexemeViewSet(viewsets.ReadOnlyModelViewSet):
    """
    GET /api/v1/lexemes/?language=yor&search=ore&pos=noun
    `search` matches the word with or without tone marks, AND its translations,
    so 'ore', 'ọ̀rẹ́' and 'friend' all find the same entry.
    """
    serializer_class = LexemeSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        qs = published_lexemes()
        params = self.request.query_params

        if language := params.get("language"):
            qs = qs.filter(language__code=language)
        if pos := params.get("pos"):
            qs = qs.filter(pos=pos)
        if search := params.get("search"):
            plain = strip_diacritics(search)
            qs = qs.filter(
                Q(text_plain__icontains=plain)
                | Q(translations_out__target__text_plain__icontains=plain)
            ).distinct()
        return qs

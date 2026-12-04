from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Lexeme


class LexemeSerializer(serializers.ModelSerializer):
    language = serializers.SlugRelatedField(slug_field="code", read_only=True)
    translations = serializers.SerializerMethodField()
    audio = serializers.SerializerMethodField()

    class Meta:
        model = Lexeme
        fields = ("id", "language", "text", "text_plain", "ipa", "pos", "note", "translations", "audio")

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_translations(self, obj):
        return [t.target.text for t in obj.translations_out.all()]

    @extend_schema_field(
        serializers.ListField(
            child=serializers.DictField(
                child=serializers.CharField(allow_blank=True, allow_null=True),
            )
        )
    )
    def get_audio(self, obj):
        request = self.context.get("request")
        # `approved_audio` is attached by the Prefetch in the view; fall back to a query if absent.
        recordings = getattr(obj, "approved_audio", None)
        if recordings is None:
            recordings = obj.recordings.filter(is_approved=True)
        return [
            {
                "url": request.build_absolute_uri(r.file.url) if request else r.file.url,
                "speaker": r.speaker,
                "dialect": r.dialect,
            }
            for r in recordings
        ]

from django.conf import settings
from rest_framework import serializers


ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/m4a",
    "audio/aac",
    "audio/wav",
    "audio/mp3",
    "audio/mpeg",
}


class PronunciationEvaluationSerializer(serializers.Serializer):
    audio = serializers.FileField(required=True, allow_empty_file=False)
    language = serializers.CharField(max_length=128, trim_whitespace=True)
    target_word = serializers.CharField(max_length=255, trim_whitespace=True)
    meaning = serializers.CharField(max_length=500, trim_whitespace=True, required=False, allow_blank=True, default="")
    phonetic_hint = serializers.CharField(max_length=500, trim_whitespace=True, required=False, allow_blank=True, default="")

    def validate_audio(self, audio):
        mime_type = (audio.content_type or "").split(";", 1)[0].strip().lower()
        if mime_type not in ALLOWED_AUDIO_MIME_TYPES:
            raise serializers.ValidationError("Upload an audio file in a supported web audio format.")
        if audio.size > settings.PRONUNCIATION_AUDIO_MAX_BYTES:
            limit_mb = settings.PRONUNCIATION_AUDIO_MAX_BYTES / (1024 * 1024)
            raise serializers.ValidationError(f"Audio must not exceed {limit_mb:g} MB.")
        audio.normalized_mime_type = mime_type
        return audio

    def validate_language(self, value):
        if not value:
            raise serializers.ValidationError("Language is required.")
        return value

    def validate_target_word(self, value):
        if not value:
            raise serializers.ValidationError("Target word is required.")
        return value

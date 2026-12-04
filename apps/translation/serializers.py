from rest_framework import serializers


class TranslationRequestSerializer(serializers.Serializer):
    text = serializers.CharField(
        max_length=4000,
        required=True,
        trim_whitespace=True,
        help_text="Text to be translated",
    )
    target_language = serializers.CharField(
        max_length=64,
        required=True,
        help_text="Target language code or name (e.g. 'yor', 'ibo', 'hau', 'swa', 'fra', 'eng')",
    )
    source_language = serializers.CharField(
        max_length=64,
        required=False,
        default="auto",
        help_text="Source language code or 'auto'",
    )
    tone_style = serializers.CharField(
        max_length=64,
        required=False,
        default="standard",
        help_text="Tone/style (e.g. 'standard', 'formal', 'colloquial', 'educational', 'proverbial')",
    )
    model = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional Gemini model override (e.g. 'gemini-2.5-flash')",
    )
    api_key = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional API key override for ad-hoc frontend testing",
    )


class TestConnectionSerializer(serializers.Serializer):
    api_key = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional API key to test directly",
    )
    model = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional Gemini model to test",
    )


class SpeechRequestSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=1000, required=True, trim_whitespace=True)
    language = serializers.ChoiceField(choices=["yor", "ibo", "hau"], required=True)


class SaveToLexiconSerializer(serializers.Serializer):
    source_text = serializers.CharField(max_length=255, required=True)
    target_text = serializers.CharField(max_length=255, required=True)
    source_language_code = serializers.CharField(max_length=16, required=True)
    target_language_code = serializers.CharField(max_length=16, required=True)
    pos = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    ipa = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(
        choices=["draft", "reviewed", "published"],
        required=False,
        default="draft",
    )

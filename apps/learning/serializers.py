from rest_framework import serializers

from apps.lexicon.models import Lexeme


class ReviewSubmitSerializer(serializers.Serializer):
    lexeme = serializers.PrimaryKeyRelatedField(queryset=Lexeme.objects.filter(status=Lexeme.Status.PUBLISHED))
    quality = serializers.IntegerField(min_value=0, max_value=5)

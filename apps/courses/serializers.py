from rest_framework import serializers

from .models import Course


class CourseSerializer(serializers.ModelSerializer):
    language_code = serializers.CharField(source="language.code", read_only=True)
    language_name = serializers.CharField(source="language.name", read_only=True)
    is_selected = serializers.BooleanField(read_only=True)

    class Meta:
        model = Course
        fields = ("id", "title", "description", "level", "language_code", "language_name", "is_selected")


class CourseSelectionSerializer(serializers.Serializer):
    course_id = serializers.PrimaryKeyRelatedField(
        source="course",
        queryset=Course.objects.filter(is_published=True),
    )


class ExerciseHelpSerializer(serializers.Serializer):
    question_index = serializers.IntegerField(min_value=0)

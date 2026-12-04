import hashlib
import logging

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.translation.services.gemini_client import GeminiTranslationError, GeminiTranslationService

from .models import Course, CourseEnrollment, Lesson
from .serializers import CourseSelectionSerializer, CourseSerializer, ExerciseHelpSerializer


logger = logging.getLogger(__name__)


class CourseListView(APIView):
    """Courses available for the signed-in learner to choose from."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Courses"],
        summary="List available courses",
        description=(
            "Returns every published course together with a `is_selected` flag indicating "
            "whether the authenticated learner is already enrolled in that course."
        ),
        responses={
            200: CourseSerializer(many=True),
            401: OpenApiResponse(description="Access token is missing or invalid."),
        },
    )
    def get(self, request):
        selected_ids = set(request.user.course_enrollments.values_list("course_id", flat=True))
        courses = Course.objects.filter(is_published=True).select_related("language")
        data = CourseSerializer(courses, many=True).data
        for item in data:
            item["is_selected"] = item["id"] in selected_ids
        return Response(data)


@extend_schema_view(
    get=extend_schema(
        tags=["Courses"],
        summary="List selected courses",
        description="Returns the courses the authenticated learner has enrolled in.",
        responses={
            200: CourseSerializer(many=True),
            401: OpenApiResponse(description="Access token is missing or invalid."),
        },
    ),
    post=extend_schema(
        tags=["Courses"],
        summary="Select a course",
        description=(
            "Persists the course a learner selected after signing in. The course must exist "
            "and be published. Returns 201 when the enrollment is newly created, otherwise 200."
        ),
        request=CourseSelectionSerializer,
        responses={
            200: OpenApiResponse(description="The learner was already enrolled in this course."),
            201: OpenApiResponse(description="Enrollment created for the selected course."),
            400: OpenApiResponse(description="The submitted course_id is invalid or unpublished."),
            401: OpenApiResponse(description="Access token is missing or invalid."),
        },
    ),
)
class CourseSelectionView(APIView):
    """Persist the course a learner selected after signing in."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        enrollments = CourseEnrollment.objects.filter(user=request.user).select_related("course__language")
        return Response(CourseSerializer([entry.course for entry in enrollments], many=True).data)

    def post(self, request):
        serializer = CourseSelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enrollment, created = CourseEnrollment.objects.get_or_create(
            user=request.user,
            course=serializer.validated_data["course"],
        )
        return Response(
            {"message": "Course selected.", "course": CourseSerializer(enrollment.course).data},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


@login_required
def language_picker(request):
    courses = Course.objects.filter(is_published=True).select_related("language")
    selected_ids = set(request.user.course_enrollments.values_list("course_id", flat=True))
    return render(request, "courses/language_picker.html", {"courses": courses, "selected_ids": selected_ids})


@login_required
@require_POST
def select_course(request, course_id):
    course = get_object_or_404(Course, pk=course_id, is_published=True)
    CourseEnrollment.objects.get_or_create(user=request.user, course=course)
    return redirect("courses:course-home", course_id=course.id)


@login_required
def course_home(request, course_id):
    course = get_object_or_404(Course.objects.select_related("language").prefetch_related("units__lessons"), pk=course_id, is_published=True)
    if not CourseEnrollment.objects.filter(user=request.user, course=course).exists():
        return redirect("courses:language-picker")
    return render(request, "courses/course_home.html", {"course": course})


@login_required
def random_lesson(request, course_id):
    """Start a randomly selected lesson from an enrolled course."""
    course = get_object_or_404(Course, pk=course_id, is_published=True)
    if not CourseEnrollment.objects.filter(user=request.user, course=course).exists():
        return redirect("courses:language-picker")

    lesson = Lesson.objects.filter(unit__course=course).order_by("?").first()
    if lesson is None:
        return redirect("courses:course-home", course_id=course.id)
    return redirect("courses:lesson-test", lesson_id=lesson.id)


@login_required
def lesson_test(request, lesson_id):
    """Teach a lesson's vocabulary, then check listening, recall, and spelling skills."""
    lesson = get_object_or_404(
        Lesson.objects.select_related("unit__course__language").prefetch_related(
            "lexemes__translations_out__target",
            "exercises__lexeme__translations_out__target",
        ),
        pk=lesson_id,
    )
    if not CourseEnrollment.objects.filter(user=request.user, course=lesson.unit.course).exists():
        return redirect("courses:language-picker")
    def meaning_for(lexeme, fallback=""):
        return next(
            (translation.target.text for translation in lexeme.translations_out.all()
             if translation.target.language.code == "eng"),
            fallback,
        )

    # Exercises retain the intended teaching order; lessons without generated
    # exercises can still be studied from their attached lexemes.
    words, seen_ids = [], set()
    for exercise in lesson.exercises.all():
        if exercise.lexeme and exercise.lexeme_id not in seen_ids:
            seen_ids.add(exercise.lexeme_id)
            words.append({
                "word": exercise.lexeme.text,
                "meaning": meaning_for(exercise.lexeme, exercise.prompt),
                "note": exercise.lexeme.note,
            })
    for lexeme in lesson.lexemes.all():
        if lexeme.id not in seen_ids:
            seen_ids.add(lexeme.id)
            words.append({"word": lexeme.text, "meaning": meaning_for(lexeme), "note": lexeme.note})

    # The browser makes the final selection/order interaction.  Supplying a
    # shared word bank lets every multiple-choice question offer four distinct,
    # lesson-relevant options whenever the lesson contains four or more words.
    return render(
        request,
        "courses/lesson_test.html",
        {"lesson": lesson, "exercises": words, "quiz_words": words},
    )


class ExerciseHelpView(APIView):
    """Gemini hint endpoint; access is limited to learners who selected the course."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Courses"],
        summary="Get AI exercise hint",
        description=(
            "Returns a Gemini-generated hint for a single exercise within a lesson. "
            "The learner must be enrolled in the lesson's course. Responses may fall back to "
            "a compact offline explanation when the provider is unavailable."
        ),
        request=ExerciseHelpSerializer,
        responses={
            200: OpenApiResponse(description="AI-generated exercise hint."),
            400: OpenApiResponse(description="Invalid question_index, or the question does not exist."),
            401: OpenApiResponse(description="Access token is missing or invalid."),
            403: OpenApiResponse(description="The learner has not selected this course."),
            503: OpenApiResponse(description="The AI provider is unavailable."),
        },
    )
    def post(self, request, lesson_id):
        lesson = get_object_or_404(
            Lesson.objects.select_related("unit__course__language").prefetch_related("exercises"),
            pk=lesson_id,
        )
        if not CourseEnrollment.objects.filter(user=request.user, course=lesson.unit.course).exists():
            return Response({"detail": "Select this course before requesting AI help."}, status=status.HTTP_403_FORBIDDEN)

        serializer = ExerciseHelpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        exercises = list(lesson.exercises.all())
        index = serializer.validated_data["question_index"]
        if index >= len(exercises):
            return Response({"question_index": ["This question does not exist."]}, status=status.HTTP_400_BAD_REQUEST)

        exercise = exercises[index]
        try:
            english_meaning = next(
                (translation.target.text for translation in exercise.lexeme.translations_out.all()
                 if translation.target.language.code == "eng"),
                exercise.prompt,
            ) if exercise.lexeme else exercise.prompt
            word_digest = hashlib.sha256(exercise.correct_answer.casefold().encode("utf-8")).hexdigest()
            # Cache backends such as memcached permit only ASCII-safe keys.
            cache_key = f"course-word-help:v1:{lesson.unit.course.language.code}:{word_digest}"
            data = cache.get(cache_key)
            if data is None:
                data = GeminiTranslationService().explain_for_learner(
                    text=exercise.correct_answer,
                    language=lesson.unit.course.language.name,
                    meaning=english_meaning,
                    context=lesson.notes,
                )
                # Repeated study sessions should be instant and should not
                # spend another Gemini request for the same vocabulary item.
                cache.set(cache_key, data, timeout=60 * 60 * 24)
        except GeminiTranslationError as exc:
            provider_status = exc.details.get("http_status") if exc.details else None
            response_status = provider_status if provider_status in {400, 401, 403, 429, 500, 502, 503, 504} else status.HTTP_503_SERVICE_UNAVAILABLE
            logger.warning("Course Gemini help failed: code=%s status=%s", exc.code, response_status)
            # Do not block the lesson when the external provider is slow or
            # unavailable. Gemini still supplies richer examples when it is
            # healthy; this compact fallback lets the learner keep studying.
            if exc.code in {"REQUEST_TIMEOUT", "NETWORK_ERROR", "HTTP_500", "HTTP_502", "HTTP_503", "HTTP_504"}:
                return Response({
                    "meaning": english_meaning,
                    "part_of_speech": "",
                    "usage": f"Use “{exercise.correct_answer}” when you want to express “{english_meaning}”.",
                    "pronunciation": "Use the speaker button to hear the word.",
                    "ipa": "",
                    "examples": [{"target": exercise.correct_answer, "english": english_meaning}],
                    "metadata": {"source": "lesson fallback", "gemini_status": exc.code},
                })
            return Response({"code": exc.code, "message": exc.message}, status=response_status)
        return Response(data)
import hashlib
import logging


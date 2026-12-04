from pathlib import Path
from tempfile import NamedTemporaryFile

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.base.account_utils import get_tokens_for_user
from apps.base.choices import StatusChoices
from apps.languages.models import Language
from apps.user.models import User
from .models import Course, CourseEnrollment, Lesson, Unit


class VocabularyCourseImportTests(TestCase):
    def test_import_creates_a_course_and_lesson_test_page(self):
        csv_data = (
            "id,category,english,pos,yoruba,igbo,hausa,french,japanese,japanese_romaji,notes\n"
            "1,greetings,hello,phrase,Báwo ni,Ndewo,Sannu,Bonjour,こんにちは,konnichiwa,\n"
        )
        with NamedTemporaryFile(mode="w", suffix=".csv", encoding="utf-8", delete=False) as source:
            source.write(csv_data)
            path = Path(source.name)
        self.addCleanup(path.unlink)
        call_command("import_vocab_courses", str(path))
        self.assertEqual(Course.objects.count(), 5)
        lesson = Lesson.objects.get(unit__course__language__code="yor")
        user = User.objects.create_user(
            email="preview@example.com", password="StrongPassword123!", first_name="Preview", last_name="User",
            is_active=True, otp_verified=True, status=StatusChoices.ACTIVE,
        )
        from .models import CourseEnrollment
        CourseEnrollment.objects.create(user=user, course=lesson.unit.course)
        self.client.force_login(user)
        response = self.client.get(reverse("courses:lesson-test", args=[lesson.pk]))
        self.assertContains(response, "Learn this word")
        self.assertContains(response, '"word"')
        self.assertContains(response, "Listening check")
        self.assertContains(response, "Build the word")
        self.assertContains(response, "Say it aloud")
        self.assertContains(response, "/api/pronunciation/evaluate/")
        self.assertContains(response, "quiz-word-data")


class CourseSelectionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="learner@example.com", password="StrongPassword123!", first_name="Ada", last_name="Learner",
            is_active=True, otp_verified=True, status=StatusChoices.ACTIVE,
        )
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(self.user)['access']}")

    def test_authenticated_user_can_select_published_course(self):
        language = Language.objects.create(
            code="yor", name="Yoruba", is_active=True
        )
        course = Course.objects.create(language=language, title="Yoruba basics", is_published=True)
        response = self.client.post("/api/v1/courses/selected/", {"course_id": course.id}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["course"]["id"], course.id)

    def test_authenticated_root_redirects_to_language_picker_without_a_loop(self):
        self.client.force_authenticate(user=None)
        self.client.force_login(self.user)
        response = self.client.get("/", follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/language_picker.html")

    def test_enrolled_user_can_start_a_random_lesson(self):
        language = Language.objects.create(code="ibo", name="Igbo", is_active=True)
        course = Course.objects.create(language=language, title="Igbo basics", is_published=True)
        unit = Unit.objects.create(course=course, title="Greetings")
        lesson = Lesson.objects.create(unit=unit, title="Hello")
        CourseEnrollment.objects.create(user=self.user, course=course)
        self.client.force_authenticate(user=None)
        self.client.force_login(self.user)

        response = self.client.get(reverse("courses:random-lesson", args=[course.pk]))

        self.assertRedirects(response, reverse("courses:lesson-test", args=[lesson.pk]))

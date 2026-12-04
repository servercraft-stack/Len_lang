from django.db import models


class Course(models.Model):
    class Level(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    language = models.ForeignKey("languages.Language", on_delete=models.PROTECT, related_name="courses")
    title = models.CharField(max_length=128)
    level = models.CharField(max_length=16, choices=Level.choices, default=Level.BEGINNER)
    description = models.TextField(blank=True)
    is_published = models.BooleanField(default=False)

    def __str__(self):
        return self.title


class CourseEnrollment(models.Model):
    """A learner's explicitly selected course."""

    user = models.ForeignKey("user.User", on_delete=models.CASCADE, related_name="course_enrollments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    selected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "course"), name="unique_user_course_enrollment"),
        ]

    def __str__(self):
        return f"{self.user} / {self.course}"


class Unit(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="units")
    title = models.CharField(max_length=128)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["course", "order"]

    def __str__(self):
        return f"{self.course.title} / {self.title}"


class Lesson(models.Model):
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=128)
    order = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True, help_text="Teaching notes shown to the learner (also grounding for the AI tutor)")
    lexemes = models.ManyToManyField("lexicon.Lexeme", blank=True, related_name="lessons")

    class Meta:
        ordering = ["unit", "order"]

    def __str__(self):
        return self.title


class Exercise(models.Model):
    class Type(models.TextChoices):
        MULTIPLE_CHOICE = "mcq", "Multiple choice"
        TYPE_ANSWER = "type", "Type the answer"
        MATCH_PAIRS = "match", "Match pairs"
        LISTEN_TYPE = "listen", "Listen and type"

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="exercises")
    type = models.CharField(max_length=8, choices=Type.choices)
    prompt = models.CharField(max_length=255)
    lexeme = models.ForeignKey("lexicon.Lexeme", null=True, blank=True, on_delete=models.SET_NULL,
                               help_text="The word this exercise tests (drives SRS)")
    correct_answer = models.CharField(max_length=255)
    choices = models.JSONField(default=list, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["lesson", "order"]

    def __str__(self):
        return f"{self.get_type_display()}: {self.prompt}"

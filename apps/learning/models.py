from django.conf import settings
from django.db import models
from django.utils import timezone


class UserLexemeProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="progress")
    lexeme = models.ForeignKey("lexicon.Lexeme", on_delete=models.CASCADE, related_name="progress")
    ease = models.FloatField(default=2.5)
    interval_days = models.PositiveIntegerField(default=0)
    repetitions = models.PositiveIntegerField(default=0)
    due_date = models.DateField(default=timezone.localdate, db_index=True)
    last_reviewed = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "lexeme")
        indexes = [models.Index(fields=["user", "due_date"])]

    def __str__(self):
        return f"{self.user} / {self.lexeme.text} due {self.due_date}"


class ReviewLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_logs")
    lexeme = models.ForeignKey("lexicon.Lexeme", on_delete=models.CASCADE)
    quality = models.PositiveSmallIntegerField()
    reviewed_at = models.DateTimeField(default=timezone.now)

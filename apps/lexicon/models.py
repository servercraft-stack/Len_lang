from django.db import models

from .utils import normalize_nfc, strip_diacritics


class Lexeme(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        REVIEWED = "reviewed", "Reviewed"
        PUBLISHED = "published", "Published"

    language = models.ForeignKey("languages.Language", on_delete=models.PROTECT, related_name="lexemes")
    text = models.CharField(max_length=255, help_text="With tone marks / diacritics")
    text_plain = models.CharField(max_length=255, db_index=True, editable=False)
    ipa = models.CharField(max_length=255, blank=True)
    pos = models.CharField("part of speech", max_length=16, blank=True)
    note = models.CharField(max_length=255, blank=True, help_text="Usage note / disambiguation")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["text_plain", "text"]
        indexes = [models.Index(fields=["language", "status"])]

    def save(self, *args, **kwargs):
        self.text = normalize_nfc(self.text)
        self.text_plain = strip_diacritics(self.text)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.text} [{self.language.code}]"


class Translation(models.Model):
    source = models.ForeignKey(Lexeme, on_delete=models.CASCADE, related_name="translations_out")
    target = models.ForeignKey(Lexeme, on_delete=models.CASCADE, related_name="translations_in")

    class Meta:
        unique_together = ("source", "target")

    def __str__(self):
        return f"{self.source.text} -> {self.target.text}"


def audio_upload_path(instance, filename):
    return f"audio/{instance.lexeme.language.code}/{instance.lexeme_id}/{filename}"


class AudioRecording(models.Model):
    lexeme = models.ForeignKey(Lexeme, on_delete=models.CASCADE, related_name="recordings")
    file = models.FileField(upload_to=audio_upload_path)
    speaker = models.CharField(max_length=128, blank=True)
    dialect = models.CharField(max_length=64, blank=True)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Audio for {self.lexeme.text} ({self.speaker or 'unknown'})"

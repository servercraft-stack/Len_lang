from django.db import models


class Language(models.Model):
    code = models.CharField(max_length=8, unique=True, help_text="ISO 639-3, e.g. yor, ibo, hau, swa, eng")
    name = models.CharField(max_length=64)
    is_tonal = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False, help_text="Visible to learners")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"

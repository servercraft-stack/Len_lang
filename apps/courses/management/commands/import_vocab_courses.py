"""Build starter courses and practice exercises from a parallel vocabulary CSV."""

import csv
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.courses.models import Course, Exercise, Lesson, Unit
from apps.languages.models import Language
from apps.lexicon.models import Lexeme, Translation


LANGUAGES = {
    "yoruba": ("yor", "Yorùbá", True),
    "igbo": ("ibo", "Igbo", True),
    "hausa": ("hau", "Hausa", True),
    "french": ("fra", "French", False),
    "japanese": ("jpn", "Japanese", False),
}

CATEGORY_TITLES = {
    "greetings": "Greetings & Courtesy",
    "pronouns": "People & Pronouns",
    "questions": "Questions",
    "numbers": "Numbers",
    "colors": "Colours",
    "family": "Family & Relationships",
    "body": "The Body",
    "food": "Food & Drink",
    "animals": "Animals",
    "nature": "Nature & Weather",
    "places": "Places",
    "travel": "Travel & Directions",
    "time": "Time & Routine",
    "daily": "Daily Life",
    "social": "Social Conversations",
    "health": "Health & Wellbeing",
    "things": "Everyday Things",
    "adjectives": "Descriptions",
    "verbs": "Essential Verbs",
    "phrases": "Useful Phrases",
}


class Command(BaseCommand):
    help = "Compile vocabulary CSV rows into polished starter courses and exercises."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default="vocab_batch1.csv")
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Replace units and lessons in matching generated course titles.",
        )

    def handle(self, *args, **options):
        path = Path(options["csv_path"])
        if not path.exists():
            raise CommandError(f"Vocabulary CSV was not found: {path}")

        with path.open(encoding="utf-8-sig", newline="") as csv_file:
            rows = list(csv.DictReader(csv_file))
        required = {"category", "english", "pos", *LANGUAGES}
        if not rows or not required.issubset(rows[0]):
            missing = ", ".join(sorted(required - set(rows[0] if rows else [])))
            raise CommandError(f"CSV is missing required columns: {missing}")

        grouped_rows = defaultdict(list)
        for row in rows:
            if row["english"].strip():
                grouped_rows[row["category"].strip()].append(row)

        with transaction.atomic():
            english, _ = Language.objects.get_or_create(
                code="eng", defaults={"name": "English", "is_active": True}
            )
            language_models = {}
            for column, (code, name, tonal) in LANGUAGES.items():
                language, _ = Language.objects.update_or_create(
                    code=code,
                    defaults={"name": name, "is_tonal": tonal, "is_active": True},
                )
                language_models[column] = language

            for column, language in language_models.items():
                course = self._build_course(
                    language, column, english, grouped_rows, options["replace"]
                )
                self.stdout.write(self.style.SUCCESS(
                    f"{course.title}: {course.units.count()} units compiled"
                ))

    def _build_course(self, language, column, english, grouped_rows, replace):
        title = f"{language.name} Starter Course"
        course, created = Course.objects.get_or_create(
            language=language,
            title=title,
            defaults={
                "level": Course.Level.BEGINNER,
                "description": (
                    f"Build a practical foundation in {language.name} through everyday vocabulary, "
                    "short expressions, and guided recall practice."
                ),
                "is_published": True,
            },
        )
        if not created and course.units.exists() and not replace:
            self.stdout.write(self.style.WARNING(
                f"Skipped {title}; use --replace to rebuild its generated lessons."
            ))
            return course
        if not created:
            course.units.all().delete()
            course.level = Course.Level.BEGINNER
            course.is_published = True
            course.save(update_fields=["level", "is_published"])

        for unit_order, (category, rows) in enumerate(grouped_rows.items(), start=1):
            title = CATEGORY_TITLES.get(category, category.replace("_", " ").title())
            unit = Unit.objects.create(course=course, title=title, order=unit_order)
            lesson = Lesson.objects.create(
                unit=unit,
                title=f"{title}: Core Vocabulary",
                order=1,
                notes=(
                    f"Learn {len(rows)} high-frequency {title.lower()} terms. "
                    "Read each word aloud, review the usage notes, then complete the quick check."
                ),
            )
            for exercise_order, row in enumerate(rows, start=1):
                target_text = row[column].strip()
                if not target_text:
                    continue
                english_lexeme = self._lexeme(english, row["english"], row["pos"], "")
                target_lexeme = self._lexeme(
                    language, target_text, row["pos"], row.get("notes", "")
                )
                Translation.objects.get_or_create(source=target_lexeme, target=english_lexeme)
                lesson.lexemes.add(target_lexeme)
                Exercise.objects.create(
                    lesson=lesson,
                    type=Exercise.Type.TYPE_ANSWER,
                    prompt=f"How do you say ‘{row['english']}’ in {language.name}?",
                    lexeme=target_lexeme,
                    correct_answer=target_text,
                    order=exercise_order,
                )
        return course

    @staticmethod
    def _lexeme(language, text, pos, note):
        lexeme, _ = Lexeme.objects.get_or_create(
            language=language,
            text=text.strip(),
            defaults={"pos": pos.strip(), "note": note.strip(), "status": Lexeme.Status.PUBLISHED},
        )
        return lexeme

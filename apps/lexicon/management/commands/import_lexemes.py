import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.languages.models import Language
from apps.lexicon.models import Lexeme, Translation
from apps.lexicon.utils import normalize_nfc


class Command(BaseCommand):
    help = (
        "Import words from a CSV with columns: text,pos,english[,ipa]. "
        "Separate several English glosses with ';'. Safe to re-run (idempotent)."
    )

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--language", required=True, help="ISO 639-3 code, e.g. yor")
        parser.add_argument("--name", help="Language display name (used if the language is new)")
        parser.add_argument("--tonal", action="store_true", help="Mark the language as tonal (if new)")
        parser.add_argument("--publish", action="store_true", help="Import as published instead of draft")

    @transaction.atomic
    def handle(self, *args, **opts):
        status = Lexeme.Status.PUBLISHED if opts["publish"] else Lexeme.Status.DRAFT
        code = opts["language"]

        lang, _ = Language.objects.get_or_create(
            code=code,
            defaults={"name": opts.get("name") or code, "is_tonal": opts["tonal"], "is_active": True},
        )
        english, _ = Language.objects.get_or_create(
            code="eng", defaults={"name": "English", "is_active": True}
        )

        created = updated = links = 0
        try:
            f = open(opts["csv_path"], newline="", encoding="utf-8-sig")
        except OSError as e:
            raise CommandError(e)

        with f:
            reader = csv.DictReader(f)
            missing = {"text", "pos", "english"} - set(reader.fieldnames or [])
            if missing:
                raise CommandError(f"CSV is missing columns: {', '.join(sorted(missing))}")

            for row in reader:
                text = normalize_nfc(row["text"])
                if not text:
                    continue
                pos = row["pos"].strip()
                lexeme, was_created = Lexeme.objects.update_or_create(
                    language=lang, text=text, pos=pos,
                    defaults={"ipa": (row.get("ipa") or "").strip(), "status": status},
                )
                created += was_created
                updated += not was_created

                for gloss in filter(None, (g.strip() for g in row["english"].split(";"))):
                    en, _ = Lexeme.objects.get_or_create(
                        language=english, text=gloss, pos=pos, defaults={"status": status}
                    )
                    _, link_created = Translation.objects.get_or_create(source=lexeme, target=en)
                    links += link_created

        self.stdout.write(self.style.SUCCESS(
            f"{lang.name}: {created} created, {updated} updated, {links} translation links added "
            f"(status={status})"
        ))

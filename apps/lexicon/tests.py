from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.languages.models import Language
from apps.lexicon.models import Lexeme
from apps.lexicon.utils import strip_diacritics


class UtilsTests(TestCase):
    def test_strip_diacritics(self):
        self.assertEqual(strip_diacritics("ọ̀rẹ́"), "ore")
        self.assertEqual(strip_diacritics("Ẹ káàbọ̀"), "e kaabo")
        self.assertEqual(strip_diacritics("ɓoyayye"), "boyayye")


class ImportAndApiTests(TestCase):
    def setUp(self):
        call_command("import_lexemes", "data/yoruba_starter.csv", "--language", "yor",
                     "--name", "Yoruba", "--tonal", "--publish", verbosity=0)
        self.client = APIClient()

    def test_import_is_idempotent(self):
        before = Lexeme.objects.count()
        call_command("import_lexemes", "data/yoruba_starter.csv", "--language", "yor", "--publish", verbosity=0)
        self.assertEqual(Lexeme.objects.count(), before)

    def test_search_without_tone_marks(self):
        r = self.client.get("/api/v1/lexemes/", {"language": "yor", "search": "ore"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x["text"] for x in r.json()["results"]], ["ọ̀rẹ́"])
        self.assertEqual(r.json()["results"][0]["translations"], ["friend"])

    def test_search_by_english(self):
        r = self.client.get("/api/v1/lexemes/", {"language": "yor", "search": "water"})
        self.assertEqual([x["text"] for x in r.json()["results"]], ["omi"])

    def test_drafts_are_hidden(self):
        Lexeme.objects.filter(language__code="yor").update(status="draft")
        r = self.client.get("/api/v1/lexemes/", {"language": "yor"})
        self.assertEqual(r.json()["count"], 0)

from datetime import date

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.lexicon.models import Lexeme
from apps.learning.services.srs import SRSState, review


class SRSTests(SimpleTestCase):
    today = date(2026, 1, 1)

    def test_first_success_is_one_day(self):
        s, due = review(SRSState(), 4, self.today)
        self.assertEqual((s.interval, s.repetitions), (1, 1))
        self.assertEqual(due, date(2026, 1, 2))

    def test_second_success_is_six_days(self):
        s, _ = review(SRSState(), 4, self.today)
        s, due = review(s, 4, self.today)
        self.assertEqual(s.interval, 6)

    def test_failure_resets(self):
        s, _ = review(SRSState(ease=2.5, interval=20, repetitions=5), 1, self.today)
        self.assertEqual((s.interval, s.repetitions), (1, 0))
        self.assertGreaterEqual(s.ease, 1.3)

    def test_bad_quality(self):
        with self.assertRaises(ValueError):
            review(SRSState(), 6, self.today)


class ReviewApiTests(TestCase):
    def setUp(self):
        call_command("import_lexemes", "data/yoruba_starter.csv", "--language", "yor", "--publish", verbosity=0)
        self.user = get_user_model().objects.create_user("amaka", password="x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_flow(self):
        new = self.client.get("/api/v1/reviews/new/", {"language": "yor", "limit": 3}).json()
        self.assertEqual(len(new), 3)
        r = self.client.post("/api/v1/reviews/", {"lexeme": new[0]["id"], "quality": 4}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["interval_days"], 1)
        # not due today anymore, and no longer offered as "new"
        due = self.client.get("/api/v1/reviews/due/").json()
        self.assertEqual(due, [])
        new2 = self.client.get("/api/v1/reviews/new/", {"language": "yor", "limit": 50}).json()
        self.assertNotIn(new[0]["id"], [x["id"] for x in new2])

    def test_requires_login(self):
        self.assertEqual(APIClient().get("/api/v1/reviews/due/").status_code, 403)

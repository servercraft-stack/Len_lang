from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.base.account_utils import get_tokens_for_user
from apps.base.choices import StatusChoices

User = get_user_model()


class UserModelTests(TestCase):
    def test_create_user(self):
        user = User.objects.create_user(
            email="testuser@example.com",
            password="StrongPassword123!",
            first_name="Ada",
            last_name="Lovelace",
            is_active=True,
            status=StatusChoices.ACTIVE,
        )
        self.assertEqual(user.email, "testuser@example.com")
        self.assertEqual(user.get_full_name(), "Ada Lovelace")
        self.assertEqual(user.get_short_name(), "Ada")
        self.assertTrue(user.check_password("StrongPassword123!"))
        self.assertIsNotNone(user.id)


class UserAuthApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="learner@example.com",
            password="StrongPassword123!",
            first_name="Chioma",
            last_name="Okeke",
            is_active=True,
            otp_verified=True,
            status=StatusChoices.ACTIVE,
        )
        self.client = APIClient()

    def test_login_returns_jwt_tokens(self):
        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": "learner@example.com", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("tokens", data)
        self.assertIn("access", data["tokens"])
        self.assertIn("refresh", data["tokens"])
        self.assertEqual(data["user"]["email"], "learner@example.com")

    def test_jwt_access_token_authenticates_profile(self):
        tokens = get_tokens_for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self.client.get("/api/v1/auth/profile/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["email"], "learner@example.com")

    def test_jwt_access_token_authenticates_learner_endpoint(self):
        tokens = get_tokens_for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self.client.get("/api/v1/reviews/due/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

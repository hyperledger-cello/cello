import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from django.test import SimpleTestCase, TestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken
from common.utils import safe_urljoin
from organization.models import Organization
from user.models import UserProfile


class SafeUrljoinTests(SimpleTestCase):
    """
    Unit tests for Issue #768: Deal with the trailing slash of agent URL.

    The fix uses safe_urljoin() instead of urllib.parse.urljoin() to correctly
    preserve path segments in the base URL regardless of whether the user
    stored the agent_url with or without a trailing slash.
    """

    def test_base_without_slash_health_endpoint(self):
        """safe_urljoin correctly handles base URL without trailing slash."""
        self.assertEqual(
            safe_urljoin("http://127.0.0.1:5001", "health"),
            "http://127.0.0.1:5001/health"
        )

    def test_base_with_slash_health_endpoint(self):
        """safe_urljoin works correctly when base URL already has trailing slash."""
        self.assertEqual(
            safe_urljoin("http://127.0.0.1:5001/", "health"),
            "http://127.0.0.1:5001/health"
        )

    def test_base_with_path_without_slash(self):
        """safe_urljoin preserves path segment when base has no trailing slash."""
        self.assertEqual(
            safe_urljoin("http://example.com/api", "health"),
            "http://example.com/api/health"
        )

    def test_base_with_path_and_slash(self):
        """safe_urljoin works correctly when base path already ends with slash."""
        self.assertEqual(
            safe_urljoin("http://example.com/api/", "health"),
            "http://example.com/api/health"
        )

    def test_organizations_endpoint(self):
        self.assertEqual(
            safe_urljoin("http://example.com/api", "organizations"),
            "http://example.com/api/organizations"
        )

    def test_nodes_status_endpoint(self):
        self.assertEqual(
            safe_urljoin("http://example.com/api", "nodes/status"),
            "http://example.com/api/nodes/status"
        )

    def test_channels_endpoint(self):
        self.assertEqual(
            safe_urljoin("http://example.com/api", "channels"),
            "http://example.com/api/channels"
        )

    def test_chaincodes_install_endpoint(self):
        self.assertEqual(
            safe_urljoin("http://example.com/api", "chaincodes/install"),
            "http://example.com/api/chaincodes/install"
        )

    def test_original_urljoin_bug(self):
        """Documents the original bug: stdlib urljoin drops path segments."""
        from urllib.parse import urljoin
        # This is the bug: /api is silently dropped
        self.assertEqual(urljoin("http://example.com/api", "health"), "http://example.com/health")
        # safe_urljoin fixes it
        self.assertEqual(safe_urljoin("http://example.com/api", "health"), "http://example.com/api/health")


class CelloTokenVerifyViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org = Organization.objects.create(
            name="org1.example.com",
            agent_url="http://127.0.0.1:5001",
        )
        self.user = UserProfile.objects.create_user(
            username="active-user",
            email="active@example.com",
            password="test-password",
            organization=self.org,
        )

    def test_valid_active_user_token_returns_200(self):
        token = str(AccessToken.for_user(self.user))
        resp = self.client.post("/api/v1/token-verify", {"token": token}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["data"]["user"]["email"], self.user.email)

    def test_inactive_user_token_returns_400(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        token = str(AccessToken.for_user(self.user))
        resp = self.client.post("/api/v1/token-verify", {"token": token}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["msg"], "invalid token")

    def test_missing_user_id_claim_returns_400(self):
        token = str(AccessToken())
        resp = self.client.post("/api/v1/token-verify", {"token": token}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["msg"], "invalid token")

    def test_malformed_user_id_claim_returns_400(self):
        access_token = AccessToken()
        access_token["user_id"] = "not-a-uuid"
        resp = self.client.post(
            "/api/v1/token-verify",
            {"token": str(access_token)},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["msg"], "invalid token")

    def test_unknown_user_id_returns_400(self):
        access_token = AccessToken()
        access_token["user_id"] = "00000000-0000-0000-0000-000000000000"
        resp = self.client.post(
            "/api/v1/token-verify",
            {"token": str(access_token)},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["msg"], "invalid token")

    def test_invalid_signature_returns_400(self):
        resp = self.client.post("/api/v1/token-verify", {"token": "not-a-jwt"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["msg"], "invalid token")

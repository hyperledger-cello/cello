#
# SPDX-License-Identifier: Apache-2.0
#
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from organization.models import Organization
from user.models import UserProfile

USERS = "/api/v1/users"


class UserListPaginationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org = Organization.objects.create(
            name="org1.example.com",
            agent_url="http://agent-org1:8080/api/v1/",
            msp_id="Org1MSP",
        )
        self.user = self.make_user("admin")
        token = RefreshToken.for_user(self.user).access_token
        self.auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    def make_user(self, tag):
        return UserProfile.objects.create_user(
            username=tag,
            email=f"{tag}@example.com",
            password="pw12345!",
            organization=self.org,
        )

    def list_users(self, query=""):
        return self.client.get(f"{USERS}{query}", **self.auth)

    def test_first_page(self):
        for i in range(2):
            self.make_user(f"user{i}")
        res = self.list_users("?page=1&per_page=2")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["total"], 3)
        self.assertEqual(len(res.data["data"]["data"]), 2)

    def test_page_past_the_end_does_not_error(self):
        # One user, so there is only one page: page 5 is out of range.
        res = self.list_users("?page=5")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["total"], 1)
        # Out-of-range pages return the last page, as the chaincode list does.
        self.assertEqual(len(res.data["data"]["data"]), 1)

    def test_page_past_the_end_after_shrinking(self):
        # The dashboard is on page 2, then users are deleted so that only
        # one page remains: requesting page 2 again must not fail.
        extra = [self.make_user(f"user{i}") for i in range(10)]
        self.assertEqual(self.list_users("?page=2").status_code, 200)
        for user in extra:
            user.delete()
        res = self.list_users("?page=2")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["total"], 1)

    def test_invalid_page_is_a_validation_error(self):
        self.assertEqual(self.list_users("?page=0").status_code, 400)
        self.assertEqual(self.list_users("?page=abc").status_code, 400)


class UserDestroyTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org = Organization.objects.create(
            name="org1.example.com",
            agent_url="http://agent-org1:8080/api/v1/",
            msp_id="Org1MSP",
        )
        self.other_org = Organization.objects.create(
            name="org2.example.com",
            agent_url="http://agent-org2:8080/api/v1/",
            msp_id="Org2MSP",
        )
        self.admin = UserProfile.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="pw12345!",
            organization=self.org,
        )
        token = RefreshToken.for_user(self.admin).access_token
        self.auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    def test_destroy_user_in_same_organization(self):
        target = UserProfile.objects.create_user(
            username="member",
            email="member@example.com",
            password="pw12345!",
            organization=self.org,
        )
        res = self.client.delete(f"{USERS}/{target.id}", **self.auth)
        self.assertEqual(res.status_code, 204)
        self.assertFalse(UserProfile.objects.filter(id=target.id).exists())

    def test_destroy_user_in_other_organization_fails(self):
        other_user = UserProfile.objects.create_user(
            username="other",
            email="other@example.com",
            password="pw12345!",
            organization=self.other_org,
        )
        res = self.client.delete(f"{USERS}/{other_user.id}", **self.auth)
        self.assertNotEqual(res.status_code, 204)
        self.assertTrue(UserProfile.objects.filter(id=other_user.id).exists())

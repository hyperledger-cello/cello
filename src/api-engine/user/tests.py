# Copyright IBM Corp. All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0
#
from django.test import TestCase
from rest_framework import status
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

    def test_page_past_the_end_returns_last_page_users(self):
        for i in range(3):
            self.make_user(f"user{i}")

        last = self.list_users("?page=2&per_page=2")
        beyond = self.list_users("?page=5&per_page=2")

        self.assertEqual(last.status_code, 200)
        self.assertEqual(beyond.status_code, 200)
        self.assertEqual(beyond.data["data"]["total"], 4)
        last_ids = [user["id"] for user in last.data["data"]["data"]]
        self.assertEqual(len(last_ids), 2)
        self.assertEqual(
            [user["id"] for user in beyond.data["data"]["data"]], last_ids
        )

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


class UserAPITestBase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.create(
            name="org-one",
            msp_id="OrgOneMSP",
        )
        self.other_organization = Organization.objects.create(
            name="org-two",
            msp_id="OrgTwoMSP",
        )
        self.admin_user = self.create_user(
            "admin@example.com",
            self.organization,
            role=UserProfile.Role.ADMIN,
        )
        self.regular_user = self.create_user(
            "member@example.com",
            self.organization,
            role=UserProfile.Role.USER,
        )

    def create_user(self, email, organization, role=UserProfile.Role.USER):
        user = UserProfile(
            username=email,
            email=email,
            organization=organization,
            role=role,
        )
        user.set_password("test-password")
        user.save()
        return user

    def create_user_request(self, actor, payload):
        self.client.force_authenticate(user=actor)
        return self.client.post("/api/v1/users", payload, format="json")

    def delete_user_request(self, actor, target_id):
        self.client.force_authenticate(user=actor)
        return self.client.delete(f"/api/v1/users/{target_id}")


class UserCreateTests(UserAPITestBase):
    def test_admin_can_create_regular_user_in_same_organization(self):
        response = self.create_user_request(
            self.admin_user,
            {
                "email": "new-user@example.com",
                "password": "secret-password",
                "role": UserProfile.Role.USER,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = UserProfile.objects.get(email="new-user@example.com")
        self.assertEqual(str(created.organization_id), str(self.organization.id))
        self.assertEqual(created.role, UserProfile.Role.USER)
        self.assertTrue(created.check_password("secret-password"))
        self.assertEqual(response.data["data"]["id"], str(created.id))

    def test_admin_can_create_admin_user_in_same_organization(self):
        response = self.create_user_request(
            self.admin_user,
            {
                "email": "new-admin@example.com",
                "password": "secret-password",
                "role": UserProfile.Role.ADMIN,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = UserProfile.objects.get(email="new-admin@example.com")
        self.assertEqual(str(created.organization_id), str(self.organization.id))
        self.assertEqual(created.role, UserProfile.Role.ADMIN)

    def test_regular_user_cannot_create_user(self):
        response = self.create_user_request(
            self.regular_user,
            {
                "email": "blocked-user@example.com",
                "password": "secret-password",
                "role": UserProfile.Role.USER,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            UserProfile.objects.filter(
                email="blocked-user@example.com"
            ).exists()
        )

    def test_regular_user_cannot_create_admin_account(self):
        response = self.create_user_request(
            self.regular_user,
            {
                "email": "escalated-admin@example.com",
                "password": "secret-password",
                "role": UserProfile.Role.ADMIN,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            UserProfile.objects.filter(
                email="escalated-admin@example.com"
            ).exists()
        )

    def test_anonymous_user_cannot_create_user(self):
        response = self.create_user_request(
            None,
            {
                "email": "anon-created@example.com",
                "password": "secret-password",
                "role": UserProfile.Role.ADMIN,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(
            UserProfile.objects.filter(
                email="anon-created@example.com"
            ).exists()
        )

    def test_admin_cannot_create_user_with_invalid_role(self):
        response = self.create_user_request(
            self.admin_user,
            {
                "email": "invalid-role@example.com",
                "password": "secret-password",
                "role": "SUPERUSER",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            UserProfile.objects.filter(
                email="invalid-role@example.com"
            ).exists()
        )

    def test_regular_user_retains_list_profile_and_password_access(self):
        self.create_user("other@example.com", self.other_organization)
        self.client.force_authenticate(user=self.regular_user)

        list_response = self.client.get("/api/v1/users")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["data"]["total"], 2)

        profile_response = self.client.get("/api/v1/users/profile")
        self.assertEqual(profile_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            profile_response.data["data"]["email"],
            self.regular_user.email,
        )

        password_response = self.client.put(
            "/api/v1/users/password",
            {"password": "updated-password"},
            format="json",
        )
        self.assertEqual(
            password_response.status_code,
            status.HTTP_204_NO_CONTENT,
        )
        self.regular_user.refresh_from_db()
        self.assertTrue(self.regular_user.check_password("updated-password"))


class UserDeleteTests(UserAPITestBase):
    def test_admin_can_delete_user_in_same_organization(self):
        target = self.create_user("target@example.com", self.organization)

        response = self.delete_user_request(self.admin_user, target.id)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(UserProfile.objects.filter(id=target.id).exists())

    def test_regular_user_cannot_delete_user_in_same_organization(self):
        target = self.create_user("target@example.com", self.organization)

        response = self.delete_user_request(self.regular_user, target.id)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(UserProfile.objects.filter(id=target.id).exists())

    def test_regular_user_cannot_delete_user_in_another_organization(self):
        target = self.create_user("other@example.com", self.other_organization)

        response = self.delete_user_request(self.regular_user, target.id)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(UserProfile.objects.filter(id=target.id).exists())

    def test_regular_user_deleting_malformed_id_returns_403(self):
        response = self.delete_user_request(self.regular_user, "not-a-uuid")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_cannot_delete_user_in_another_organization(self):
        target = self.create_user("other@example.com", self.other_organization)

        response = self.delete_user_request(self.admin_user, target.id)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(UserProfile.objects.filter(id=target.id).exists())

    def test_deleting_nonexistent_user_returns_404(self):
        response = self.delete_user_request(
            self.admin_user,
            "00000000-0000-0000-0000-000000000000",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_deleting_user_with_malformed_id_returns_400(self):
        initial_count = UserProfile.objects.count()
        for invalid_id in ("not-a-uuid", "123"):
            with self.subTest(invalid_id=invalid_id):
                response = self.delete_user_request(
                    self.admin_user,
                    invalid_id,
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST,
                )

        self.assertEqual(UserProfile.objects.count(), initial_count)

    def test_anonymous_user_cannot_delete_user(self):
        target = self.create_user("target@example.com", self.organization)

        response = self.delete_user_request(None, target.id)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(UserProfile.objects.filter(id=target.id).exists())

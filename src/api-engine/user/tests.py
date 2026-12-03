# Copyright IBM Corp. All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0
#
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from organization.models import Organization
from user.models import UserProfile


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

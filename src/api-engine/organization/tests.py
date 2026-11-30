#
# SPDX-License-Identifier: Apache-2.0
#
from django.core.management import call_command
from django.db.migrations.exceptions import IrreversibleError
from django.test import TestCase, TransactionTestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from organization.models import Organization
from organization.serializers import OrganizationCreateBody, OrganizationUpdateBody
from user.models import UserProfile


class OrganizationMigrationTests(TransactionTestCase):
    def test_nullable_msp_id_migration_cannot_be_unapplied(self):
        first = Organization.objects.create(name="first.example.com")
        second = Organization.objects.create(name="second.example.com")

        with self.assertRaises(IrreversibleError):
            call_command("migrate", "organization", "0003", verbosity=0)

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertIsNone(first.msp_id)
        self.assertIsNone(second.msp_id)


class OrganizationCreateBodyTests(TestCase):
    def test_create_normalizes_omitted_empty_and_null_optional_fields(self):
        org_omitted = OrganizationCreateBody(data={"name": "omitted.example.com"})
        self.assertTrue(org_omitted.is_valid(), org_omitted.errors)
        created_omitted = org_omitted.save()
        self.assertIsNone(created_omitted.agent_url)
        self.assertIsNone(created_omitted.msp_id)

        org_empty = OrganizationCreateBody(
            data={
                "name": "empty.example.com",
                "agent_url": "",
                "msp_id": "",
            }
        )
        self.assertTrue(org_empty.is_valid(), org_empty.errors)
        created_empty = org_empty.save()
        self.assertIsNone(created_empty.agent_url)
        self.assertIsNone(created_empty.msp_id)

        org_null = OrganizationCreateBody(
            data={
                "name": "null.example.com",
                "agent_url": None,
                "msp_id": None,
            }
        )
        self.assertTrue(org_null.is_valid(), org_null.errors)
        created_null = org_null.save()
        self.assertIsNone(created_null.agent_url)
        self.assertIsNone(created_null.msp_id)

    def test_create_rejects_duplicate_values(self):
        Organization.objects.create(
            name="existing.example.com",
            agent_url="https://existing-agent.example.com",
            msp_id="ExistingMSP",
        )
        for field, value in (
            ("name", "existing.example.com"),
            ("agent_url", "https://existing-agent.example.com"),
            ("msp_id", "ExistingMSP"),
        ):
            with self.subTest(field=field):
                payload = {"name": "unique.example.com", field: value}
                serializer = OrganizationCreateBody(data=payload)
                self.assertFalse(serializer.is_valid())
                self.assertIn(field, serializer.errors)


class OrganizationUpdateBodyTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(
            name="org.example.com",
            agent_url="https://agent.example.com",
            msp_id="Org1MSP",
        )
        self.other_organization = Organization.objects.create(
            name="other.example.com",
            agent_url="https://other-agent.example.com",
            msp_id="OtherMSP",
        )

    def update_organization(self, data):
        serializer = OrganizationUpdateBody(
            data=data,
            context={"organization": self.organization},
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        return serializer.save()

    def test_can_clear_agent_url(self):
        self.update_organization({
            "name": self.organization.name,
            "agent_url": "",
        })

        self.organization.refresh_from_db()
        self.assertIsNone(self.organization.agent_url)
        self.assertEqual(self.organization.msp_id, "Org1MSP")

    def test_can_clear_agent_url_with_explicit_null(self):
        self.update_organization({
            "name": self.organization.name,
            "agent_url": None,
        })

        self.organization.refresh_from_db()
        self.assertIsNone(self.organization.agent_url)
        self.assertEqual(self.organization.msp_id, "Org1MSP")

    def test_can_clear_msp_id(self):
        self.update_organization({
            "name": self.organization.name,
            "msp_id": "",
        })

        self.organization.refresh_from_db()
        self.assertIsNone(self.organization.msp_id)
        self.assertEqual(self.organization.agent_url, "https://agent.example.com")

    def test_can_clear_msp_id_with_explicit_null(self):
        self.update_organization({
            "name": self.organization.name,
            "msp_id": None,
        })

        self.organization.refresh_from_db()
        self.assertIsNone(self.organization.msp_id)
        self.assertEqual(self.organization.agent_url, "https://agent.example.com")

    def test_partial_update_preserves_omitted_fields(self):
        serializer = OrganizationUpdateBody(
            data={"msp_id": ""},
            context={"organization": self.organization},
            partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()

        self.organization.refresh_from_db()
        self.assertEqual(self.organization.name, "org.example.com")
        self.assertEqual(self.organization.agent_url, "https://agent.example.com")
        self.assertIsNone(self.organization.msp_id)

    def test_omitted_optional_fields_are_preserved(self):
        self.update_organization({
            "name": "updated.example.com",
        })

        self.organization.refresh_from_db()
        self.assertEqual(self.organization.name, "updated.example.com")
        self.assertEqual(self.organization.agent_url, "https://agent.example.com")
        self.assertEqual(self.organization.msp_id, "Org1MSP")

    def test_can_update_both_optional_fields_together(self):
        self.update_organization({
            "name": self.organization.name,
            "agent_url": "https://new-agent.example.com",
            "msp_id": "UpdatedOrg1MSP",
        })

        self.organization.refresh_from_db()
        self.assertEqual(self.organization.name, "org.example.com")
        self.assertEqual(
            self.organization.agent_url, "https://new-agent.example.com"
        )
        self.assertEqual(self.organization.msp_id, "UpdatedOrg1MSP")

    def test_valid_update_with_unchanged_and_changed_values(self):
        self.update_organization({
            "name": "renamed.example.com",
            "agent_url": self.organization.agent_url,
            "msp_id": self.organization.msp_id,
        })

        self.organization.refresh_from_db()
        self.assertEqual(self.organization.name, "renamed.example.com")
        self.assertEqual(self.organization.agent_url, "https://agent.example.com")
        self.assertEqual(self.organization.msp_id, "Org1MSP")

    def test_invalid_agent_url_is_rejected(self):
        for bad_url in ("not-a-url", "http://", "ws://agent.example.com"):
            with self.subTest(agent_url=bad_url):
                serializer = OrganizationUpdateBody(
                    data={
                        "name": self.organization.name,
                        "agent_url": bad_url,
                    },
                    context={"organization": self.organization},
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("agent_url", serializer.errors)

    def test_duplicate_values_from_other_organization_are_rejected(self):
        for field, value in (
            ("name", self.other_organization.name),
            ("agent_url", self.other_organization.agent_url),
            ("msp_id", self.other_organization.msp_id),
        ):
            with self.subTest(field=field):
                payload = {
                    "name": self.organization.name,
                    "agent_url": self.organization.agent_url,
                    "msp_id": self.organization.msp_id,
                    field: value,
                }
                serializer = OrganizationUpdateBody(
                    data=payload,
                    context={"organization": self.organization},
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn(field, serializer.errors)


class OrganizationUpdateEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.create(
            name="org.example.com",
            agent_url="https://agent.example.com",
            msp_id="Org1MSP",
        )
        self.other_organization = Organization.objects.create(
            name="other.example.com",
            agent_url="https://other-agent.example.com",
            msp_id="OtherMSP",
        )
        self.admin_user = UserProfile.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="testpass123",
            organization=self.organization,
            role=UserProfile.Role.ADMIN,
        )
        self.member_user = UserProfile.objects.create_user(
            username="member",
            email="member@example.com",
            password="testpass123",
            organization=self.organization,
            role=UserProfile.Role.USER,
        )
        self.admin_token = str(
            RefreshToken.for_user(self.admin_user).access_token
        )
        self.member_token = str(
            RefreshToken.for_user(self.member_user).access_token
        )
        self.url = f"/api/v1/organizations/{self.organization.id}"

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")

    def test_put_clears_optional_fields_and_preserves_omitted(self):
        self._auth(self.admin_token)

        res = self.client.put(
            self.url,
            {"name": self.organization.name, "agent_url": ""},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "SUCCESSFUL")
        self.assertIsNone(res.data["data"]["agent_url"])
        self.assertEqual(res.data["data"]["msp_id"], "Org1MSP")

        res = self.client.put(
            self.url,
            {"name": "updated.example.com", "msp_id": ""},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["data"]["name"], "updated.example.com")
        self.assertIsNone(res.data["data"]["agent_url"])
        self.assertIsNone(res.data["data"]["msp_id"])

    def test_put_can_clear_msp_id_for_two_organizations(self):
        self._auth(self.admin_token)

        res1 = self.client.put(
            self.url,
            {"name": self.organization.name, "msp_id": ""},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertIsNone(res1.data["data"]["msp_id"])

        other_url = f"/api/v1/organizations/{self.other_organization.id}"
        res2 = self.client.put(
            other_url,
            {"name": self.other_organization.name, "msp_id": None},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertIsNone(res2.data["data"]["msp_id"])

        self.organization.refresh_from_db()
        self.other_organization.refresh_from_db()
        self.assertIsNone(self.organization.msp_id)
        self.assertIsNone(self.other_organization.msp_id)

    def test_put_rejects_invalid_url_and_duplicates(self):
        self._auth(self.admin_token)

        res = self.client.put(
            self.url,
            {"name": self.organization.name, "agent_url": "not-a-url"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.put(
            self.url,
            {"name": self.other_organization.name},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_put_requires_admin_role(self):
        self._auth(self.member_token)

        res = self.client.put(
            self.url,
            {"name": "blocked.example.com"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

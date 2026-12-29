# SPDX-License-Identifier: Apache-2.0

from unittest.mock import Mock, patch

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from node.models import Node
from organization.models import Organization
from user.models import UserProfile

NODES = "/api/v1/nodes"


class NodeViewSetTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.agent = self.enterContext(patch("node.service.requests"))
        self.agent.get.return_value.json.return_value = {"status": Node.Status.RUNNING}
        self.user, self.nodes = self.make_organization(1, 3)
        self.other_user, self.other_nodes = self.make_organization(2, 2)
        self.client.force_authenticate(self.user)

    def make_organization(self, number, count):
        org = Organization.objects.create(
            name=f"org{number}.example.com",
            agent_url=f"http://agent-org{number}:8080/api/v1/",
            msp_id=f"Org{number}MSP",
        )
        user = UserProfile.objects.create_user(
            username=f"user{number}",
            email=f"user{number}@example.com",
            organization=org,
        )
        nodes = [
            Node.objects.create(
                organization=org, name=f"peer{i}", type=Node.Type.PEER, tls="tls"
            )
            for i in range(count)
        ]
        return user, nodes

    def test_list_returns_only_callers_nodes_and_total(self):
        for user, nodes in ((self.user, self.nodes), (self.other_user, self.other_nodes)):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                response = self.client.get(NODES)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                result = response.data["data"]
                self.assertCountEqual(
                    [item["id"] for item in result["data"]],
                    [str(node.id) for node in nodes],
                )
                self.assertEqual(result["total"], len(nodes))

    def test_missing_container_does_not_hide_other_nodes(self):
        missing = self.nodes[1]

        def agent_get(url, params=None):
            response = Mock(status_code=200)
            if params and params["name"] == missing.name:
                response.status_code = 404
                response.json.return_value = {"detail": "No such container"}
            else:
                response.json.return_value = {"status": Node.Status.RUNNING}
            return response

        self.agent.get.side_effect = agent_get
        response = self.client.get(NODES)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result = response.data["data"]
        self.assertEqual(result["total"], len(self.nodes))
        self.assertEqual(
            {item["name"]: item["status"] for item in result["data"]},
            {
                node.name: (
                    Node.Status.FAILED if node == missing else Node.Status.RUNNING
                )
                for node in self.nodes
            },
        )

    def test_page_past_end_returns_last_page_and_full_organization_total(self):
        response = self.client.get(NODES, {"page": 99, "per_page": 2})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result = response.data["data"]
        self.assertEqual(len(result["data"]), 1)
        self.assertEqual(result["total"], len(self.nodes))

    def test_invalid_page_is_rejected(self):
        for page in (0, "abc"):
            with self.subTest(page=page):
                response = self.client.get(NODES, {"page": page})
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_allows_name_used_in_another_organization(self):
        self.client.force_authenticate(self.other_user)
        self.agent.post.return_value.json.return_value = {"tls": "peer-tls"}
        payload = {"name": self.nodes[-1].name, "type": Node.Type.PEER}
        response = self.client.post(NODES, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.agent.post.assert_called_once_with(
            self.other_user.organization.agent_url + "nodes", json=payload
        )
        node = Node.objects.get(id=response.data["data"]["id"])
        self.assertEqual(str(node.organization_id), str(self.other_user.organization_id))
        self.assertEqual(node.name, payload["name"])
        self.assertEqual(node.type, payload["type"])
        self.assertEqual(node.tls, "peer-tls")

    def test_duplicate_name_is_rejected_before_contacting_agent(self):
        payload = {"name": self.nodes[0].name, "type": Node.Type.PEER}
        response = self.client.post(NODES, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.agent.get.assert_not_called()
        self.agent.post.assert_not_called()

    def test_list_and_create_require_authentication(self):
        self.client.force_authenticate(None)
        response = self.client.get(NODES)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        payload = {"name": "peer3", "type": Node.Type.PEER}
        response = self.client.post(NODES, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

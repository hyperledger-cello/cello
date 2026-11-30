#
# SPDX-License-Identifier: Apache-2.0
#
import json
import os
import unittest
from unittest.mock import patch

from server import handle_call_tool


class CredentialTests(unittest.IsolatedAsyncioTestCase):
    @patch("server.run_tool", return_value={"ok": True})
    async def test_valid_key_and_page_reach_the_shared_registry(self, run):
        key = "0123456789ab." + "x" * 43
        with patch.dict(os.environ, {"CELLO_API_KEY": key}):
            response = await handle_call_tool("list_nodes", {"page": 2})

        name, arguments, context = run.call_args.args
        self.assertEqual(name, "list_nodes")
        self.assertEqual(arguments, {"page": 2})
        self.assertEqual(context.auth_header, f"Api-Key {key}")
        self.assertTrue(json.loads(response[0].text)["ok"])

    @patch("server.run_tool")
    async def test_invalid_key_reports_a_configuration_error(self, run):
        with patch.dict(os.environ, {"CELLO_API_KEY": "example-placeholder"}):
            response = await handle_call_tool("list_nodes", {})

        run.assert_not_called()
        self.assertEqual(json.loads(response[0].text), {
            "ok": False,
            "error": "CELLO_API_KEY is not a valid Cello API key",
        })

    @patch("server.run_tool", return_value={"ok": True})
    async def test_health_reaches_shared_registry_without_credentials(self, run):
        with patch.dict(os.environ, {"CELLO_API_KEY": ""}):
            response = await handle_call_tool("check_health", {})

        self.assertEqual(run.call_args.args[2].auth_header, "")
        self.assertTrue(json.loads(response[0].text)["ok"])

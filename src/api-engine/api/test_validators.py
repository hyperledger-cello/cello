# SPDX-License-Identifier: Apache-2.0

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from common.validators import validate_url


class AgentURLTests(SimpleTestCase):
    def test_accepts_http_and_https(self):
        for host in ("agent.example.com", "agent"):
            for scheme in ("http", "https"):
                url = f"{scheme}://{host}:8080/api/v1/"
                with self.subTest(url=url):
                    self.assertEqual(validate_url(url), url)

    def test_rejects_ftp_and_ftps(self):
        for host in ("agent.example.com", "agent"):
            for scheme in ("ftp", "ftps"):
                url = f"{scheme}://{host}/"
                with self.subTest(url=url), self.assertRaises(ValidationError):
                    validate_url(url)

# SPDX-License-Identifier: Apache-2.0

from django.test import SimpleTestCase
from rest_framework import status

from api.utils import common
from common import responses


class OpenAPIResponseTests(SimpleTestCase):
    def test_authentication_and_permission_descriptions(self):
        for module in (common, responses):
            with self.subTest(module=module.__name__):
                descriptions = module.with_common_response()
                self.assertEqual(
                    descriptions[status.HTTP_401_UNAUTHORIZED],
                    "Missing or invalid authentication credentials",
                )
                self.assertEqual(
                    descriptions[status.HTTP_403_FORBIDDEN], "Permission denied"
                )

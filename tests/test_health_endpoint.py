import unittest

import httpx

from main import app


class HealthEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_supports_get_and_head(self):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            get_response = await client.get("/health")
            head_response = await client.head("/health")

        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(get_response.json(), {"status": "ok"})
        self.assertEqual(head_response.status_code, 200)
        self.assertEqual(head_response.content, b"")

from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase


class ApiFoundationTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def test_health_endpoint_returns_json_without_authentication(self):
        response = self.client.get("/api/v1/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_csrf_endpoint_returns_token_and_sets_httponly_cookie(self):
        response = self.client.get("/api/v1/auth/csrf/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["csrfToken"])
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertTrue(response.cookies[settings.CSRF_COOKIE_NAME]["httponly"])
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_frontend_shell_serves_spa_for_deep_routes(self):
        if not (settings.FRONTEND_DIST_DIR / "index.html").is_file():
            self.skipTest("Run npm run build before testing the production SPA route")

        response = self.client.get("/app/attendance/submit")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response["Content-Type"])
        self.assertIn("<div id=\"root\"></div>", response.content.decode())

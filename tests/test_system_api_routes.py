import unittest
from unittest.mock import Mock
from flask import Flask

from routes.system import register_system_routes


class SystemApiRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True

    def test_csrf_token_endpoint_keeps_response_contract(self):
        register_system_routes(self.app, get_db=Mock(), generate_csrf=lambda: "csrf-test")
        response = self.app.test_client().get("/api/csrf-token")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"csrf_token": "csrf-test"})

    def test_health_endpoint_reports_database_and_closes_connection(self):
        connection = Mock()
        cursor = connection.cursor.return_value
        cursor.fetchone.return_value = {"total": 42}
        register_system_routes(self.app, get_db=lambda: connection, generate_csrf=lambda: "x")
        response = self.app.test_client().get("/api/health")
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"], "healthy")
        self.assertEqual(payload["services"]["database"]["resource_count"], 42)
        connection.close.assert_called_once()

    def test_health_endpoint_degrades_when_database_fails(self):
        register_system_routes(
            self.app,
            get_db=Mock(side_effect=RuntimeError("db unavailable")),
            generate_csrf=lambda: "x",
        )
        response = self.app.test_client().get("/api/health")
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"], "degraded")
        self.assertEqual(payload["services"]["database"]["status"], "error")


if __name__ == "__main__":
    unittest.main()

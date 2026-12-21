import unittest
from flask import Flask

from routes.resources import register_resource_routes


class FakeService:
    def __init__(self):
        self.catalog_kwargs = None

    def list_src_tags(self, query):
        return {"ok": True, "tags": [{"source": "quark", "cnt": 2, "q": query}]}

    def list_catalog(self, **kwargs):
        self.catalog_kwargs = kwargs
        return {
            "items": [{"id": 1, "password": "" if kwargs["hide_secrets"] else "pw"}],
            "total": 1, "page": kwargs["page"], "per_page": kwargs["per_page"],
            "total_pages": 1, "importing": False,
        }

    def list_sources(self, query):
        return [{"source": "quark", "count": 3, "q": query}]

    def get_detail(self, resource_id, hide_secrets):
        if resource_id == 404:
            return {"error": "资源不存在"}, 404
        return {"item": {"id": resource_id, "password": "" if hide_secrets else "pw"}}, 200


class ResourceRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test"
        self.service = FakeService()
        register_resource_routes(self.app, service=self.service)
        self.client = self.app.test_client()

    def test_src_tags_preserve_payload(self):
        response = self.client.get("/api/src_tags?q=drama")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["ok"], True)
        self.assertEqual(response.get_json()["tags"][0]["q"], "drama")

    def test_catalog_caps_page_size_and_masks_guest_secrets(self):
        response = self.client.get("/api/resources?page=2&per_page=500&q=%20film%20&filter=电影&source=quark")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["page"], 2)
        self.assertEqual(self.service.catalog_kwargs["per_page"], 100)
        self.assertEqual(self.service.catalog_kwargs["query"], "film")
        self.assertTrue(self.service.catalog_kwargs["hide_secrets"])
        self.assertEqual(payload["items"][0]["password"], "")

    def test_logged_in_catalog_keeps_passwords(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 11
        response = self.client.get("/api/resources")
        self.assertEqual(response.get_json()["items"][0]["password"], "pw")
        self.assertFalse(self.service.catalog_kwargs["hide_secrets"])
        self.assertEqual(self.service.catalog_kwargs["user_id"], 11)

    def test_detail_missing_resource_keeps_404_contract(self):
        missing = self.client.get("/api/resource/404/detail")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.get_json(), {"error": "资源不存在"})
        found = self.client.get("/api/resource/7/detail")
        self.assertEqual(found.get_json()["item"]["id"], 7)
        self.assertEqual(found.get_json()["item"]["password"], "")

    def test_sources_preserve_list_payload(self):
        response = self.client.get("/api/sources?q=show")
        self.assertEqual(response.get_json(), [{"source": "quark", "count": 3, "q": "show"}])

    def test_endpoint_names_remain_stable(self):
        self.assertIn("api_resources", self.app.view_functions)
        self.assertIn("api_src_tags", self.app.view_functions)
        self.assertIn("api_sources", self.app.view_functions)
        self.assertIn("api_resource_detail", self.app.view_functions)


if __name__ == "__main__":
    unittest.main()

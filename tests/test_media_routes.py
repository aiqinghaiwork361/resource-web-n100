import unittest
from flask import Flask

from routes.media import register_media_routes


class MediaRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True

    def test_missing_url_keeps_bad_request_contract(self):
        register_media_routes(self.app, get_redis=lambda: None,
                              url_validator=lambda url: (True, "ok"))
        response = self.app.test_client().get("/api/img_proxy")
        self.assertEqual(response.status_code, 400)

    def test_rejected_url_never_reaches_redis_or_origin(self):
        def unexpected_redis():
            raise AssertionError("Redis must not be accessed for a rejected URL")
        register_media_routes(
            self.app,
            get_redis=unexpected_redis,
            url_validator=lambda url: (False, "blocked"),
            http_get=lambda *args, **kwargs: self.fail("origin must not be called"),
        )
        response = self.app.test_client().get("/api/img_proxy?url=http://127.0.0.1/")
        self.assertEqual(response.status_code, 400)

    def test_redirect_from_origin_is_not_followed(self):
        class Response:
            status_code = 302
            headers = {"Location": "http://127.0.0.1/admin"}
            content = b""
        class Redis:
            def hgetall(self, key): return {}
        calls = []
        def http_get(url, **kwargs):
            calls.append(kwargs)
            return Response()
        register_media_routes(
            self.app,
            get_redis=Redis,
            url_validator=lambda url: (True, "ok"),
            http_get=http_get,
        )
        response = self.app.test_client().get(
            "/api/img_proxy?url=https%3A%2F%2Fimage.tmdb.org%2Ft%2Fp.jpg"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls[0]["allow_redirects"], False)


if __name__ == "__main__":
    unittest.main()

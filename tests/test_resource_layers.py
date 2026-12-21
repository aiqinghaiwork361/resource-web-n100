import unittest
from unittest.mock import Mock

from repositories.resources import ResourceRepository
from services.resource_service import ResourceService, mask_secrets, merge_source


class Cursor:
    def __init__(self):
        self.calls = []
        self.one = {"total": 2, "c": 2}
        self.many = [{
            "id": 1, "title": "Film", "password": "secret", "source": "quark",
            "keyword": "film", "note": "",
        }]

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return self.one

    def fetchall(self):
        return list(self.many)


class Connection:
    def __init__(self):
        self.cur = Cursor()
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True

    def commit(self):
        self.commits += 1


class FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value


def make_service(repository, redis=None, start_online_search=None):
    redis = redis or FakeRedis()
    return ResourceService(
        repository,
        get_redis=lambda: redis,
        make_cache_key=lambda prefix, *parts: prefix + ":" + ":".join(str(p) for p in parts),
        json_default=str,
        filter_words_condition=lambda cur: ("is_filtered = 0", []),
        should_run_online_search=lambda query: True,
        start_online_search=start_online_search or (lambda query, per_page: None),
    )


class ResourceRepositoryTests(unittest.TestCase):
    def test_src_tags_query_is_parameterized_and_closes(self):
        db = Connection()
        db.cur.many = [{"source": "quark", "cnt": 2}]
        tags = ResourceRepository(lambda: db).list_src_tags("drama")
        self.assertEqual(tags, [{"source": "quark", "cnt": 2}])
        sql, params = db.cur.calls[0]
        self.assertIn("title LIKE %s OR keyword LIKE %s OR note LIKE %s", sql)
        self.assertEqual(params, ("%drama%", "%drama%", "%drama%"))
        self.assertTrue(db.closed)

    def test_detail_lookup_closes_connection(self):
        db = Connection()
        db.cur.one = {"id": 9, "title": "Film"}
        item = ResourceRepository(lambda: db).get_detail(9)
        self.assertEqual(item["id"], 9)
        self.assertEqual(db.cur.calls[0][1], (9,))
        self.assertTrue(db.closed)

    def test_search_log_commits_and_closes(self):
        db = Connection()
        ResourceRepository(lambda: db).log_search("drama", "127.0.0.1", 4)
        self.assertEqual(db.cur.calls[0][1], ("drama", "127.0.0.1", 4))
        self.assertEqual(db.commits, 1)
        self.assertTrue(db.closed)


class ResourceServiceTests(unittest.TestCase):
    def test_guest_passwords_are_masked(self):
        masked = mask_secrets([{"password": "abcd", "title": "Film"}], True)
        self.assertEqual(masked[0]["password"], "")
        kept = mask_secrets([{"password": "abcd"}], False)
        self.assertEqual(kept[0]["password"], "abcd")

    def test_plugin_sources_merge_into_other(self):
        self.assertEqual(merge_source("plugin:foo"), "other")
        self.assertEqual(merge_source("quark"), "quark")

    def test_catalog_applies_filter_words_only_to_list_query(self):
        db = Connection()
        service = make_service(ResourceRepository(lambda: db))
        payload = service.list_catalog(
            page=1, per_page=20, query="", filter_type="电影",
            source_filter="all", user_id=None, client_ip="1.1.1.1",
            hide_secrets=True,
        )
        self.assertEqual(payload["items"][0]["password"], "")
        self.assertEqual(payload["total"], 2)
        self.assertFalse(payload["importing"])
        count_sql = [sql for sql, _ in db.cur.calls if sql.startswith("SELECT COUNT(*)")][0]
        list_sql = [sql for sql, _ in db.cur.calls if "FROM resources WHERE" in sql and "LIMIT" in sql][0]
        self.assertNotIn("is_filtered = 0", count_sql)
        self.assertIn("is_filtered = 0", list_sql)
        self.assertIn("type = %s", list_sql)
        self.assertTrue(db.closed)

    def test_empty_search_triggers_online_import_flag(self):
        db = Connection()
        db.cur.one = {"total": 0}
        db.cur.many = []
        started = []
        service = make_service(
            ResourceRepository(lambda: db),
            start_online_search=lambda query, per_page: started.append((query, per_page)),
        )
        payload = service.list_catalog(
            page=1, per_page=20, query="missing", filter_type="all",
            source_filter="all", user_id=3, client_ip="1.1.1.1",
            hide_secrets=False,
        )
        self.assertTrue(payload["importing"])
        self.assertEqual(started, [("missing", 20)])

    def test_detail_missing_resource_returns_404(self):
        repository = Mock()
        repository.get_detail.return_value = None
        payload, status = make_service(repository).get_detail(8, hide_secrets=True)
        self.assertEqual(status, 404)
        self.assertEqual(payload, {"error": "资源不存在"})

    def test_cached_catalog_skips_database(self):
        redis = FakeRedis()
        redis.store["resources::all:all:1:20"] = '{"items":[],"total":0,"page":1,"per_page":20,"total_pages":1,"importing":false}'
        repository = Mock()
        payload = make_service(repository, redis=redis).list_catalog(
            page=1, per_page=20, query="", filter_type="all",
            source_filter="all", user_id=None, client_ip=None, hide_secrets=True,
        )
        self.assertEqual(payload["total"], 0)
        repository.list_public.assert_not_called()


if __name__ == "__main__":
    unittest.main()

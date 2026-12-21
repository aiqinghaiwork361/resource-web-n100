"""Public resource catalog, detail and source-tag queries."""
import json
import threading


TYPE_FILTERS = ("电影", "剧集", "动漫", "综艺")
QUALITY_FILTERS = ("4K", "1080P", "720P")


def mask_secrets(items, hide_secrets, key="password"):
    """Hide share passwords for guests; leave authenticated payloads unchanged."""
    if items is None:
        return items
    single = isinstance(items, dict)
    seq = [items] if single else list(items)
    if hide_secrets:
        masked = []
        for item in seq:
            if isinstance(item, dict) and item.get(key):
                item = dict(item)
                item[key] = ""
            masked.append(item)
        seq = masked
    return seq[0] if single else seq


def merge_source(source):
    """Collapse plugin:* sources into the public 'other' bucket."""
    if source.startswith("plugin:"):
        return "other"
    return source


class ResourceService:
    def __init__(self, repository, *, get_redis, make_cache_key, json_default,
                 filter_words_condition, should_run_online_search,
                 start_online_search, logger=None):
        self.repository = repository
        self.get_redis = get_redis
        self.make_cache_key = make_cache_key
        self.json_default = json_default
        self.filter_words_condition = filter_words_condition
        self.should_run_online_search = should_run_online_search
        self.start_online_search = start_online_search
        self.logger = logger

    def list_src_tags(self, query):
        return {"ok": True, "tags": self.repository.list_src_tags(query)}

    def get_detail(self, resource_id, *, hide_secrets):
        item = self.repository.get_detail(resource_id)
        if not item:
            return {"error": "资源不存在"}, 404
        return {"item": mask_secrets(item, hide_secrets)}, 200

    def list_sources(self, query):
        filter_sql, filter_params = self.filter_words_condition(None)
        rows = self.repository.list_source_counts(query, filter_sql, filter_params)
        merged = {}
        for row in rows:
            key = merge_source(row["source"])
            merged[key] = merged.get(key, 0) + row["count"]
        return [{"source": key, "count": value}
                for key, value in sorted(merged.items(), key=lambda item: -item[1])]

    def list_catalog(self, *, page, per_page, query, filter_type, source_filter,
                     user_id, client_ip, hide_secrets):
        cache_key = self.make_cache_key(
            "resources", query, filter_type, source_filter, page, per_page)
        try:
            cached = self.get_redis().get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception:
            pass

        offset = (page - 1) * per_page
        conditions, params = [], []

        if query:
            conditions.append("MATCH(title, note) AGAINST(%s IN BOOLEAN MODE)")
            params.append(f"+{query}*")
            try:
                self.repository.log_search(query, client_ip, user_id)
            except Exception:
                pass

        if filter_type != "all":
            if filter_type in TYPE_FILTERS:
                conditions.append("type = %s")
                params.append(filter_type)
            elif filter_type in QUALITY_FILTERS:
                conditions.append("quality = %s")
                params.append(filter_type)

        if source_filter != "all":
            conditions.append("source = %s")
            params.append(source_filter)

        conditions.append("(link_status IS NULL OR link_status != 'dead')")

        count_where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        count_params = list(params)

        filter_sql, filter_params = self.filter_words_condition(None)
        if filter_sql:
            conditions.append(filter_sql)
            params.extend(filter_params)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        count_cache_key = self.make_cache_key("rcount", query, filter_type, source_filter)
        total = None
        try:
            cached_total = self.get_redis().get(count_cache_key)
            if cached_total:
                total = int(cached_total)
        except Exception:
            pass
        if total is None:
            total = self.repository.count_public(count_where, count_params)
            try:
                self.get_redis().setex(count_cache_key, 600, str(total))
            except Exception:
                pass
        total_pages = max(1, (total + per_page - 1) // per_page)

        items = mask_secrets(
            self.repository.list_public(
                where=where, params=params, query=query,
                per_page=per_page, offset=offset),
            hide_secrets,
        )
        payload = {
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "importing": False,
        }
        if query and total == 0 and self.should_run_online_search(query):
            self.start_online_search(query, per_page)
            payload["importing"] = True
        try:
            self.get_redis().setex(
                cache_key, 300,
                json.dumps(payload, ensure_ascii=False, default=self.json_default),
            )
        except Exception as error:
            if self.logger is not None:
                self.logger.warning(
                    "resources 缓存写入失败: %s: %s", type(error).__name__, error)
        return payload


def start_online_search_thread(target, query, per_page):
    threading.Thread(target=target, args=(query, per_page), daemon=True).start()

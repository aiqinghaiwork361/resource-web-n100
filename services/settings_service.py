"""Application service for environment-first settings resolution."""
class SettingsService:
    SECRET_KEYS = {"telegram_bot_token", "admin_pass", "tmdb_api_key", "secret_key"}
    EMPTY_SECRET_SKIP = ("telegram_bot_token", "admin_pass", "tmdb_api_key")

    def __init__(self, repository, environ, mask_secret=None):
        self._repository = repository
        self._environ = environ
        self._mask_secret = mask_secret or (lambda value: value)

    def get(self, key, default=None):
        env_value = self._environ.get(str(key).upper())
        if env_value:
            return env_value
        try:
            value = self._repository.get_value(str(key).lower())
            return value if value else default
        except Exception:
            return default

    def get_tmdb_api_key(self):
        value = self._environ.get("TMDB_API_KEY")
        if not value:
            try:
                value = self._repository.get_value("tmdb_api_key")
            except Exception:
                value = None
        if value:
            return value
        raise RuntimeError(
            "TMDB API Key 未配置：请设置环境变量 TMDB_API_KEY "
            "或在 settings 表中添加 tmdb_api_key"
        )

    def list_admin_settings(self):
        items = self._repository.list_all()
        for item in items:
            item["updated_at"] = str(item["updated_at"]) if item.get("updated_at") else ""
            if item.get("key") in self.SECRET_KEYS and item.get("value"):
                item["value_masked"] = self._mask_secret(item["value"])
                item["has_value"] = True
                item["value"] = ""
            else:
                item["has_value"] = bool(item.get("value"))
                item["value_masked"] = ""
        return {"items": items}

    def update_admin_settings(self, data):
        settings_list = data.get("settings", [])
        pairs = []
        if settings_list:
            for item in settings_list:
                if isinstance(item, dict) and "key" in item and "value" in item:
                    pairs.append((item["key"], item["value"]))
        else:
            for key, value in data.items():
                if key in ("admin_pass", "settings"):
                    continue
                pairs.append((key, value))

        sanitized = []
        for key, value in pairs:
            key = str(key).strip()
            if not key:
                continue
            if key in self.EMPTY_SECRET_SKIP and (value is None or str(value).strip() == ""):
                continue
            if key == "telegram_bot_username":
                value = str(value).strip().lstrip("@")
            sanitized.append((key, value))
        return self._repository.upsert_many(sanitized, admin_pass=data.get("admin_pass"))

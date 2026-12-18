"""Application service for environment-first settings resolution."""
class SettingsService:
    def __init__(self, repository, environ):
        self._repository = repository
        self._environ = environ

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

"""Application service for user search history."""
class UserActivityService:
    def __init__(self, repository):
        self._repository = repository

    def list_search_history(self, user_id):
        items = self._repository.list_grouped(user_id, limit=30)
        for item in items:
            item["last_at"] = str(item["last_at"]) if item.get("last_at") else ""
        return items

    def add_search_history(self, user_id, keyword):
        self._repository.add(user_id, keyword)

    def clear_search_history(self, user_id):
        self._repository.clear(user_id)

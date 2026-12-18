"""Persistence boundary for administrator resource management."""
class ResourceAdminRepository:
    SORT_COLUMNS = {"created_at", "id", "title", "source", "quality", "type", "click_count"}
    UPDATE_COLUMNS = {"title", "url", "source", "type", "quality", "year"}

    def __init__(self, connection_factory):
        self._connection_factory = connection_factory

    def list_resources(self, *, filters, sort, order, limit, offset):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            conditions, params = [], []
            for column in ("title", "note", "keyword"):
                pass
            query = filters.get("q", "")
            if query:
                conditions.append("(title LIKE %s OR note LIKE %s OR keyword LIKE %s)")
                params.extend([f"%{query}%"] * 3)
            for key, column in (("source", "source"), ("type", "type"), ("quality", "quality")):
                if filters.get(key):
                    conditions.append(f"{column} = %s")
                    params.append(filters[key])
            link_status = filters.get("link_status", "")
            if link_status in ("dead", "alive", "unknown"):
                conditions.append("link_status = %s")
                params.append(link_status)
            elif link_status == "unchecked":
                conditions.append("link_status IS NULL AND last_checked IS NULL")
            where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
            sort = sort if sort in self.SORT_COLUMNS else "created_at"
            direction = "DESC" if order == "desc" else "ASC"
            cur.execute(f"SELECT COUNT(*) as total FROM resources {where}", params)
            total = cur.fetchone()["total"]
            cur.execute(
                f"SELECT id, title, note, source, url, quality, type, year, keyword, "
                f"click_count, created_at, link_status, last_checked FROM resources {where} "
                f"ORDER BY {sort} {direction} LIMIT %s OFFSET %s",
                params + [limit, offset],
            )
            items = cur.fetchall()
            for item in items:
                item["created_at"] = str(item["created_at"]) if item.get("created_at") else ""
            cur.execute("SELECT COUNT(*) as c FROM resources")
            total_all = cur.fetchone()["c"]
            cur.execute("SELECT COUNT(DISTINCT source) as c FROM resources")
            source_count = cur.fetchone()["c"]
            cur.execute("SELECT COUNT(DISTINCT keyword) as c FROM resources")
            keyword_count = cur.fetchone()["c"]
            return {"items": items, "total": total, "stats": {
                "total_all": total_all, "source_count": source_count, "keyword_count": keyword_count}}
        finally:
            db.close()

    def update_resource(self, resource_id, fields):
        if not fields or not set(fields).issubset(self.UPDATE_COLUMNS):
            raise ValueError("unsupported resource fields")
        db = self._connection_factory()
        try:
            cur = db.cursor()
            assignments = [f"{column} = %s" for column in fields]
            cur.execute(f"UPDATE resources SET {', '.join(assignments)} WHERE id = %s",
                        list(fields.values()) + [resource_id])
            db.commit()
            return cur.rowcount
        finally:
            db.close()

    def batch(self, action, ids, keyword, value=None):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            if keyword:
                where, params = "WHERE keyword = %s", [keyword]
            else:
                placeholders = ",".join(["%s"] * len(ids))
                where, params = f"WHERE id IN ({placeholders})", list(ids)
            if action == "delete":
                cur.execute(f"DELETE FROM resources {where}", params)
                db.commit()
                return {"ok": True, "affected": cur.rowcount}
            if action == "export":
                cur.execute(
                    f"SELECT id, title, note, source, url, quality, type, password, keyword "
                    f"FROM resources {where} ORDER BY created_at DESC LIMIT 5000", params)
                lines = []
                for item in cur.fetchall():
                    title = item.get("title") or item.get("note") or ""
                    lines.append(f"{title}\t{item.get('source','')}\t{item.get('url','')}\t{item.get('password','')}")
                return {"ok": True, "data": "\n".join(lines), "count": len(lines)}
            if action in ("update_quality", "update_type"):
                column = "quality" if action == "update_quality" else "type"
                cur.execute(f"UPDATE resources SET {column} = %s {where}", [value] + params)
                db.commit()
                return {"ok": True, "affected": cur.rowcount}
            raise ValueError(f"未知操作: {action}")
        finally:
            db.close()

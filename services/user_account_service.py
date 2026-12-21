"""Business rules for administrator-managed accounts and self-service profiles."""
class UserAccountService:
    def __init__(self, repository, *, normalize_role, is_staff_role, is_superadmin_role,
                 hash_password, verify_password):
        self.repository = repository
        self.normalize_role = normalize_role
        self.is_staff_role = is_staff_role
        self.is_superadmin_role = is_superadmin_role
        self.hash_password = hash_password
        self.verify_password = verify_password

    def list_users(self, *, actor_id, actor_is_superadmin, query, role, page, per_page):
        me = self.repository.get_role_and_username(actor_id) if actor_id else None
        if me:
            current_role = self.normalize_role(me.get("role"))
            result = self.repository.list_users(
                include_privileged=actor_is_superadmin, query=query, role=role,
                limit=per_page, offset=(page - 1) * per_page)
            for item in result["items"]:
                item["role"] = self.normalize_role(item.get("role"))
            result["me"] = {"user_id": actor_id, "is_superadmin": actor_is_superadmin,
                            "role": current_role}
            result["session_user"] = {"role": current_role, "username": me.get("username")}
            return result
        result = self.repository.list_users(
            include_privileged=actor_is_superadmin, query=query, role=role,
            limit=per_page, offset=(page - 1) * per_page)
        for item in result["items"]:
            item["role"] = self.normalize_role(item.get("role"))
        result["me"] = {"user_id": actor_id, "is_superadmin": actor_is_superadmin,
                        "role": "superadmin" if actor_is_superadmin else "admin"}
        result["session_user"] = None
        return result

    def _peer_error(self, target_id, target_role, actor_id, actor_is_superadmin):
        if target_id == actor_id:
            return "不能对自己执行该操作", 403
        if actor_is_superadmin:
            if self.is_superadmin_role(target_role):
                return "不能操作其他超管", 403
            return None
        if self.is_staff_role(target_role):
            return "不能操作其他管理员", 403
        return None

    def update_user(self, uid, data, *, actor_id, actor_is_superadmin):
        if not data:
            return {"error": "无数据"}, 400
        target = self.repository.get_user(uid)
        if not target:
            return {"error": "用户不存在"}, 404
        target_role = self.normalize_role(target.get("role"))
        if uid != actor_id:
            error = self._peer_error(uid, target_role, actor_id, actor_is_superadmin)
            if error:
                return {"error": error[0]}, error[1]
        else:
            if "role" in data and self.normalize_role(data.get("role")) != target_role:
                return {"error": "不能改自己的角色"}, 403
            if "status" in data and int(data.get("status") or 0) != 1:
                return {"error": "不能禁用自己"}, 403
        new_role = self.normalize_role(data["role"]) if "role" in data else None
        if new_role == "superadmin" and not actor_is_superadmin:
            return {"error": "只有超管能设置超管角色"}, 403
        if target_role == "superadmin" and not actor_is_superadmin:
            return {"error": "不能修改超管"}, 403
        fields = {}
        for key in ("username", "email", "status"):
            if key in data:
                fields[key] = data[key]
        if "password" in data and data["password"]:
            if not actor_is_superadmin and self.is_staff_role(target_role) and uid != actor_id:
                return {"error": "只有超管能改管理员密码"}, 403
            password = str(data["password"])
            if len(password) < 6:
                return {"error": "密码至少6位"}, 400
            fields["password"] = self.hash_password(password)
        if new_role:
            fields["role"] = new_role
        if data.get("points") is not None and "points" in data:
            try:
                fields["points"] = int(data["points"])
            except Exception:
                pass
        if "telegram_id" in data:
            if not actor_is_superadmin:
                return {"error": "只有超管能改 Telegram ID"}, 403
            telegram_id = str(data.get("telegram_id") or "").strip()
            if telegram_id and not telegram_id.isdigit():
                return {"error": "Telegram ID 须为数字"}, 400
            fields["telegram_id"] = telegram_id or None
        if not fields:
            return {"error": "无有效字段"}, 400
        affected = self.repository.update_fields(uid, fields)
        return {"ok": True, "affected": affected}, 200

    def delete_user(self, uid, *, actor_id, actor_is_superadmin):
        if uid == actor_id:
            return {"error": "不能删除自己"}, 403
        target = self.repository.get_user(uid, "role")
        if not target:
            return {"error": "用户不存在"}, 404
        error = self._peer_error(uid, target.get("role"), actor_id, actor_is_superadmin)
        if error:
            return {"error": error[0]}, error[1]
        self.repository.delete_user(uid)
        return {"ok": True}, 200

    def create_user(self, data, *, actor_is_superadmin):
        username = data.get("username", "").strip()
        if not username:
            return {"error": "用户名不能为空"}, 400
        role = self.normalize_role(data.get("role", "user"))
        if role == "superadmin" and not actor_is_superadmin:
            return {"error": "只有超管能创建超管"}, 403
        password = (data.get("password") or "").strip()
        if password and len(password) < 6:
            return {"error": "密码至少6位"}, 400
        user_id = self.repository.create_user(username, data.get("email", ""), role,
                                              self.hash_password(password) if password else None)
        return {"ok": True, "id": user_id}, 200

    def bind_github(self, uid, github_id, *, actor_id, actor_is_superadmin):
        target = self.repository.get_user(uid, "role")
        if not target:
            return {"error": "用户不存在"}, 404
        error = self._peer_error(uid, target.get("role"), actor_id, actor_is_superadmin)
        if error:
            return {"error": error[0]}, error[1]
        self.repository.set_github_id(uid, github_id)
        return {"ok": True}, 200

    def unbind_github(self, uid):
        self.repository.set_github_id(uid, None)
        return {"ok": True}, 200

    def update_profile(self, uid, data):
        nickname = str(data.get("nickname") or "").strip()[:50]
        email = str(data.get("email") or "").strip()[:100]
        self.repository.update_profile(uid, nickname or None, email or None)
        return {"ok": True, "message": "个人资料已更新"}, 200

    def change_password(self, uid, data):
        old_pass = str(data.get("old_password") or "").strip()
        new_pass = str(data.get("new_password") or "").strip()
        if not old_pass or not new_pass:
            return {"error": "请输入旧密码和新密码"}, 400
        if len(new_pass) < 6:
            return {"error": "新密码至少需要 6 个字符"}, 400
        row = self.repository.get_user(uid, "password")
        if not row or not row.get("password"):
            return {"error": "用户状态异常"}, 400
        if not self.verify_password(old_pass, row["password"]):
            return {"error": "原密码不正确"}, 400
        self.repository.set_password(uid, self.hash_password(new_pass))
        return {"ok": True, "message": "密码修改成功"}, 200

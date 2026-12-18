"""Credential verification and legacy password migration service."""
class AuthenticationService:
    def __init__(self, repository, *, verify_password, hash_password, logger=None):
        self.repository = repository
        self.verify_password = verify_password
        self.hash_password = hash_password
        self.logger = logger

    def authenticate_password(self, username, password):
        user = self.repository.find_login_user(username)
        if not user:
            return None, ("用户名或密码错误", 401)
        if user.get("status") != 1:
            return None, ("账号已被禁用", 401)
        stored_password = user.get("password") or ""
        if not self.verify_password(password, stored_password):
            return None, ("用户名或密码错误", 401)
        # Only migrate after successful verification. Never write a hash for failed input.
        if stored_password and not stored_password.startswith(("$2b$", "$2a$")):
            try:
                self.repository.update_password_hash(user["id"], self.hash_password(password))
            except Exception as exc:
                if self.logger:
                    self.logger.warning("bcrypt 迁移失败 user_id=%s: %s", user["id"], exc)
        return user, None

    def record_login(self, user_id):
        self.repository.touch_last_login(user_id)

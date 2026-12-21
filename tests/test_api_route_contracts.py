import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROUTE_SOURCES = [ROOT / "app.py", *sorted((ROOT / "routes").glob("*.py"))]


def route_contracts(source):
    tree = ast.parse(source)
    contracts = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not (isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == "route"
                    and decorator.args):
                continue
            try:
                path = ast.literal_eval(decorator.args[0])
            except (ValueError, TypeError):
                continue
            methods = ["GET"]
            for keyword in decorator.keywords:
                if keyword.arg == "methods":
                    methods = ast.literal_eval(keyword.value)
            decorator_names = []
            for item in node.decorator_list:
                if isinstance(item, ast.Name):
                    decorator_names.append(item.id)
                elif isinstance(item, ast.Attribute):
                    decorator_names.append(item.attr)
                elif isinstance(item, ast.Call):
                    target = item.func
                    decorator_names.append(target.attr if isinstance(target, ast.Attribute)
                                           else target.id if isinstance(target, ast.Name) else "")
            for method in methods:
                contracts[(path, method)] = {
                    "endpoint": node.name,
                    "decorators": decorator_names,
                }
    return contracts


def load_route_contracts():
    contracts = {}
    for path in ROUTE_SOURCES:
        contracts.update(route_contracts(path.read_text(encoding="utf-8")))
    return contracts


class ApiRouteCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = load_route_contracts()

    def test_admin_settings_routes_remain_admin_protected(self):
        for method, endpoint in (("GET", "api_admin_settings"),
                                 ("POST", "api_admin_settings_update")):
            route = self.routes[("/api/admin/settings", method)]
            self.assertEqual(route["endpoint"], endpoint)
            self.assertIn("admin_required", route["decorators"])

    def test_admin_page_remains_protected(self):
        route = self.routes[("/admin", "GET")]
        self.assertEqual(route["endpoint"], "admin_page")
        self.assertIn("admin_required", route["decorators"])

    def test_admin_points_adjust_keeps_csrf_exemption_and_admin_guard(self):
        route = self.routes[("/api/admin/points/adjust", "POST")]
        self.assertEqual(route["endpoint"], "api_admin_points_adjust")
        self.assertIn("admin_required", route["decorators"])
        self.assertIn("exempt", route["decorators"])

    def test_admin_resource_routes_keep_endpoint_names_and_admin_guard(self):
        expected = {
            ("/api/admin/resources", "GET"): "api_admin_resources",
            ("/api/admin/resources/<int:rid>", "POST"): "api_admin_resource_update",
            ("/api/admin/resources/batch", "POST"): "api_admin_resources_batch",
        }
        for key, endpoint in expected.items():
            route = self.routes[key]
            self.assertEqual(route["endpoint"], endpoint)
            self.assertIn("admin_required", route["decorators"])
            self.assertNotIn("exempt", route["decorators"])

    def test_user_account_routes_keep_auth_and_csrf_contracts(self):
        admin_routes = {
            ("/api/users", "GET"): "api_users",
            ("/api/users", "POST"): "api_user_add",
            ("/api/users/<int:uid>", "POST"): "api_user_update",
            ("/api/users/<int:uid>", "DELETE"): "api_user_delete",
            ("/api/users/<int:uid>/github", "POST"): "api_user_bind_github",
        }
        for key, endpoint in admin_routes.items():
            route = self.routes[key]
            self.assertEqual(route["endpoint"], endpoint)
            self.assertIn("admin_required", route["decorators"])

        csrf_routes = {
            ("/api/user/bind_github", "POST"): "api_user_bind_github_self",
            ("/api/user/profile", "POST"): "api_user_update_profile",
            ("/api/user/change-password", "POST"): "api_user_change_password",
        }
        for key, endpoint in csrf_routes.items():
            route = self.routes[key]
            self.assertEqual(route["endpoint"], endpoint)
            self.assertIn("exempt", route["decorators"])

    def test_public_resource_routes_keep_endpoint_names(self):
        expected = {
            ("/api/resources", "GET"): "api_resources",
            ("/api/src_tags", "GET"): "api_src_tags",
            ("/api/sources", "GET"): "api_sources",
            ("/api/resource/<int:rid>/detail", "GET"): "api_resource_detail",
        }
        for key, endpoint in expected.items():
            self.assertEqual(self.routes[key]["endpoint"], endpoint)


if __name__ == "__main__":
    unittest.main()

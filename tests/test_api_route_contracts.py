import ast
import unittest
from pathlib import Path


APP_SOURCE = Path(__file__).resolve().parents[1] / "app.py"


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


class ApiRouteCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = route_contracts(APP_SOURCE.read_text(encoding="utf-8"))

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


if __name__ == "__main__":
    unittest.main()

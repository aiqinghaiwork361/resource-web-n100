"""Pure role normalization and authorization predicates.

Keep these helpers independent from Flask request/session state so routes,
services and tests share exactly the same role semantics.
"""
from __future__ import annotations


def normalize_role(role: object) -> str:
    value = str(role or "").strip().lower()
    if value in ("superadmin", "super", "root"):
        return "superadmin"
    if value == "admin":
        return "admin"
    return "user"


def is_superadmin_role(role: object) -> bool:
    return normalize_role(role) == "superadmin"


def is_staff_role(role: object) -> bool:
    """Whether a role may enter staff/admin areas."""
    return normalize_role(role) in ("admin", "superadmin")


def is_admin_role(role: object) -> bool:
    """Whether a role is a regular administrator (not a superadmin)."""
    return normalize_role(role) == "admin"

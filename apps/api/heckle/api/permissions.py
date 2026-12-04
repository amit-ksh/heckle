"""Workspace permissions shared by all authenticated routes."""

from typing import Literal

from heckle.api.errors import ApiError

type Role = Literal["admin", "tester", "viewer"]
type Action = Literal["read", "report", "test", "admin"]

PERMISSIONS: dict[Action, tuple[Role, ...]] = {
    "read": ("viewer", "tester", "admin"),
    "report": ("viewer", "tester", "admin"),
    "test": ("tester", "admin"),
    "admin": ("admin",),
}


def require_permission(role: Role, action: Action) -> None:
    allowed = PERMISSIONS[action]
    if role not in allowed:
        raise ApiError(
            403,
            "forbidden",
            "Your workspace role cannot perform this action",
            required_role=allowed[0],
        )

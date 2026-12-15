"""Workspace permissions shared by all authenticated routes."""

from typing import Literal

from heckle.api.errors import ApiError
from heckle.domain.credits import Plan

type Role = Literal["admin", "tester", "viewer"]
type Action = Literal["read", "report", "test", "admin"]
type Feature = Literal["custom_hecklers", "security_pack", "roles", "ci_gate", "alerts"]

FEATURE_PLANS: dict[Feature, Plan] = {
    "custom_hecklers": "pro",
    "security_pack": "pro",
    "roles": "team",
    "ci_gate": "team",
    "alerts": "team",
}

UPGRADE_URL = "/pricing"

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


def require_feature(features: frozenset[Feature], feature: Feature) -> None:
    if feature not in features:
        raise ApiError(
            403,
            "feature_required",
            "This feature is unavailable on your subscription",
            feature=feature,
            required_plan=FEATURE_PLANS[feature],
            upgrade_url=UPGRADE_URL,
        )

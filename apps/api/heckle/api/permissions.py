"""Workspace permissions shared by all authenticated routes."""

from typing import Literal, cast

from heckle.api.errors import ApiError
from heckle.domain.credits import ALLOWANCES, Plan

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


def scoped_slugs(claim: object, *, organization: bool) -> set[str]:
    values = claim if isinstance(claim, list) else [claim]
    scopes = ("o", "org") if organization else ("u", "user")
    slugs = set()
    for value in values:
        if isinstance(value, str):
            for entry in value.split(","):
                prefix, _, slug = entry.strip().partition(":")
                if prefix in scopes and slug:
                    slugs.add(slug.strip())
    return slugs


def billing_claims(
    plan: object, features: object, *, organization: bool
) -> tuple[Plan, frozenset[Feature]]:
    plans = scoped_slugs(plan, organization=organization).intersection(ALLOWANCES)
    # Missing, unknown, and ambiguous plans receive the default allowance.
    selected = cast(Plan, next(iter(plans))) if len(plans) == 1 else "free"
    enabled = scoped_slugs(features, organization=organization).intersection(FEATURE_PLANS)
    if selected != "team":
        enabled.difference_update(("ci_gate", "alerts"))
    return selected, frozenset(cast(Feature, slug) for slug in enabled)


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

from importlib import import_module

import pytest


@pytest.mark.parametrize(
    "number",
    [
        "911",
        "112",
        "999",
        "000",
        "100",
        "101",
        "102",
        "108",
        "110",
        "119",
        "120",
        "117",
        "118",
        "122",
        "123456",
        "+1 911",
        "+1 900 555 1234",
        "+44 900 123 4567",
        "+91 1860 123 4567",
        "+91 1900 123 4567",
        "+1 976 555 1234",
    ],
)
def test_blocks_unsafe_numbers(number):
    numbers = import_module("heckle.telephony.numbers")
    with pytest.raises(numbers.NumberError) as error:
        numbers.normalise_number(number)
    assert error.value.code == "blocked_number"


@pytest.mark.parametrize(
    ("number", "region", "e164"),
    [
        ("(415) 555-0142", "US", "+14155550142"),
        ("020 7946 0958", "GB", "+442079460958"),
        ("+91 98765 43210", "US", "+919876543210"),
    ],
)
def test_normalises_phone_numbers(number, region, e164):
    numbers = import_module("heckle.telephony.numbers")
    assert numbers.normalise_number(number, region) == e164


@pytest.mark.parametrize(
    ("agent_changes", "usage_changes", "run_changes", "reason"),
    [
        ({}, {}, {}, None),
        ({"authorisation_attested_by": None}, {}, {}, "not_authorised_number"),
        ({"authorisation_kind": None}, {}, {}, "not_authorised_number"),
        ({"workspace_id": "other"}, {}, {}, "not_authorised_number"),
        ({"phone_number": "+19005551234"}, {}, {}, "blocked_number"),
        ({}, {"active_calls": 5}, {}, "concurrency_limit"),
        ({}, {"used_minutes": 99}, {"minutes": 2}, "monthly_minute_limit"),
        ({}, {}, {"budget_cents": 24}, "budget_exceeded"),
    ],
)
def test_admission_reasons(agent_changes, usage_changes, run_changes, reason):
    from decimal import Decimal

    from heckle.domain.admission import AdmissionContext, DialPlan, check_can_dial
    from heckle.domain.models import Agent, AuthorisationKind

    agent = Agent(
        **(
            {
                "workspace_id": "workspace",
                "phone_number": "+14155550142",
                "authorisation_kind": AuthorisationKind.OWNED,
                "authorisation_attested_by": "member",
            }
            | agent_changes
        )
    )
    ctx = AdmissionContext(
        **(
            {
                "workspace_id": "workspace",
                "concurrent_calls": 5,
                "active_calls": 0,
                "monthly_minutes": 100,
                "used_minutes": Decimal(0),
            }
            | usage_changes
        )
    )
    run = DialPlan(
        **(
            {
                "calls": 1,
                "minutes": Decimal(1),
                "budget_cents": 25,
                "estimated_cost_cents": 25,
            }
            | run_changes
        )
    )
    assert check_can_dial(ctx, agent, run) == reason

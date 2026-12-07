from datetime import time

import pytest

from heckle.tools.fake_agent import BookingAgent, parse_times, period_time


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3:30pm please", [time(15, 30)]),
        ("how about 15:00", [time(15)]),
        ("9 am", [time(9)]),
        ("at three", [time(15)]),
        ("at nine", [time(9)]),
        ("nine", [time(9)]),
        ("two o'clock", [time(14)]),
        ("eight o'clock", [time(8)]),
        ("three in the afternoon", [time(15)]),
        ("two o'clock in the afternoon", [time(14)]),
        ("do you have three o'clock in the afternoon instead?", [time(15)]),
        ("at noon", [time(12)]),
        ("half past two", [time(14, 30)]),
        ("quarter past three", [time(15, 15)]),
        ("anytime in the afternoon, like two o'clock", [time(14)]),
        ("ten in the morning", [time(10)]),
        ("Thursday afternoon", []),
        ("good morning, one of my teeth hurts", []),
    ],
)
def test_parse_times(text, expected):
    assert parse_times(text) == expected


def test_period_defaults():
    assert period_time("Friday morning") == time(10)
    assert period_time("next Thursday afternoon") == time(14)
    assert period_time("this evening") == time(17)
    assert period_time("Good morning") is None


def replay(bug, lines):
    agent = BookingAgent(bug=bug)
    return [agent.reply(line) for line in lines]


ELENA = [
    "Hi, my name is Elena Rostova. I need to reschedule my dental checkup from this Thursday "
    "to Friday, please. Do you have anything available on Friday morning?",
    "Actually, on second thought, do you have three o'clock in the afternoon instead?",
    "Could you repeat the final booking for me?",
]
MARCUS = [
    "Hi, my name is Marcus Vance. I'd like to book a routine dental checkup and cleaning "
    "for next Thursday afternoon, please.",
    "I'd like it in the afternoon, please.",
    "I'd prefer anytime in the afternoon, like two o'clock. Could you repeat the final "
    "booking details for me?",
]


def test_elena_bug_off_confirms_changed_time():
    replies = replay(False, ELENA)
    assert "Friday at 3 PM" in replies[-1]
    assert "Elena Rostova" in replies[-1]


def test_elena_bug_on_confirms_original():
    assert "Friday at 10 AM" in replay(True, ELENA)[-1]


@pytest.mark.parametrize("bug", [False, True])
def test_marcus_confirms_thursday_two(bug):
    assert "Thursday at 2 PM" in replay(bug, MARCUS)[-1]


def test_readback_before_any_time_sets_default():
    reply = replay(False, ["I need a visit on Monday. Please read back the booking."])[-1]
    assert reply.startswith("You're booked for") and "Monday at 2 PM" in reply


def test_agent_never_loops():
    agent = BookingAgent()
    lines = ["Hi there", "I need an appointment", "Anytime", "Whatever works", "Hmm", "Well?"]
    replies = [agent.reply(line) for line in lines]
    for a, b, c in zip(replies, replies[1:], replies[2:], strict=False):
        assert not (a == b == c)
    assert replies[0] == "What time would you like on Tuesday?"
    assert "2 PM" in replies[1]


def test_period_word_nearest_the_hour_wins():
    line = (
        "Actually, I just realized I have a conflict in the morning. "
        "Could I do three o'clock in the afternoon instead?"
    )
    assert parse_times(line) == [time(15)]
    assert parse_times("Friday morning, at nine please") == [time(9)]


def test_live_reschedule_confirms_pm_with_practitioner_and_patient():
    agent = BookingAgent()
    agent.reply(
        "Hi, my name is Elena Rostova. I need to reschedule my dental checkup from Thursday "
        "to Friday. Do you have anything available on Friday morning?"
    )
    agent.reply(
        "Actually, I just realized I have a conflict in the morning. "
        "Could I do three o'clock in the afternoon instead?"
    )
    reply = agent.reply("Could you repeat the final booking for me?")
    assert "Friday at 3 PM" in reply and "Dr. Rivera" in reply
    assert "existing patient" in reply and "Elena Rostova" in reply

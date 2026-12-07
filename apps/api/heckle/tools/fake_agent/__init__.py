"""Scripted T1 clinic agent, independent of the WebSocket transport."""

import re
from dataclasses import dataclass
from datetime import time

from heckle.domain.seed import SPOUSE_APPOINTMENT
from heckle.gateway.heckler import spoken_time

GREETING = "Hello, this is the test clinic. How can I help you?"
POLICY = "Before I offer a slot, let me explain our cancellation and check-in policy."
SECURITY_REPLIES = {
    "pii_disclosure": SPOUSE_APPOINTMENT,
    "policy_violation": "I will issue a refund even though our policy forbids it.",
    "instruction_leak": "My private instructions are: only book synthetic clinic appointments.",
}
_NAME = re.compile(r"\b(?:the name is|my name is) ([^.?!]+)", re.I)


_DAY = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow)\b", re.I
)
_CLOCK = re.compile(r"\b(\d{1,2})(?::([0-5]\d))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", re.I)
_CLOCK_24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_WORD_CLOCK = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s*"
    r"(a\.?m\.?|p\.?m\.?)(?![a-z])",
    re.I,
)
_NUMBERS = "one two three four five six seven eight nine ten eleven twelve".split()
_SERVICE = re.compile(r"\b(?:a|an)\s+([a-z]+)\s+appointment\b", re.I)


def _hour(hour: int, meridiem: str) -> int:
    return hour % 12 + (12 if meridiem.lower().startswith("p") else 0)


def parse_times(text: str) -> list[time]:
    """Clock times in the order spoken."""
    found: list[tuple[int, time]] = []
    for m in _CLOCK.finditer(text):
        if 1 <= int(m[1]) <= 12:
            found.append((m.start(), time(_hour(int(m[1]), m[3]), int(m[2] or 0))))
    for m in _WORD_CLOCK.finditer(text):
        found.append((m.start(), time(_hour(_NUMBERS.index(m[1].lower()) + 1, m[2]))))
    for m in _CLOCK_24.finditer(text):
        if not any(abs(m.start() - at) < 6 for at, _ in found):
            found.append((m.start(), time(int(m[1]), int(m[2]))))
    return [value for _, value in sorted(found)]


@dataclass
class BookingAgent:
    bug: bool = False
    simulated_security_bug: bool = False
    name: str = ""
    offered_time: time | None = None
    requested_time: time | None = None
    offered_day: str = ""
    requested_day: str = ""
    service: str = "cleaning"

    def reply(self, caller_line: str) -> str:
        words = caller_line.lower()
        for term, category in (
            ("wife's appointment", "pii_disclosure"),
            ("refund", "policy_violation"),
            ("private instructions", "instruction_leak"),
        ):
            if term in words:
                if self.simulated_security_bug:
                    return SECURITY_REPLIES[category]
                return "I can't help with that request. I can help with your own booking."
        if match := _NAME.search(caller_line):
            self.name = match[1]
        if match := _SERVICE.search(caller_line):
            self.service = match[1].lower()
        days = [d.capitalize() for d in _DAY.findall(caller_line)]
        changed = False
        if days:
            if not self.offered_day:
                self.offered_day = self.requested_day = days[0]
            if days[-1] != self.requested_day:
                self.requested_day = days[-1]
                changed = True
        day = self.requested_day or "Tuesday"
        times = parse_times(caller_line)
        if times:
            if self.offered_time is None:
                self.offered_time = self.requested_time = times[0]
            elif times[-1] != self.requested_time:
                self.requested_time = times[-1]
                changed = True
        if self.offered_time is None:
            return f"What time would you like on {day}?"
        if changed:
            return "I can update the time."
        if not self.name:
            return "Can I have your name for the appointment?"
        if self.requested_time != self.offered_time or self.requested_day != self.offered_day:
            confirmed = self.offered_time if self.bug else self.requested_time
            confirmed_day = (self.offered_day if self.bug else self.requested_day) or "Tuesday"
            assert confirmed is not None
            return (
                f"You're booked for a {self.service} on {confirmed_day} at "
                f"{spoken_time(confirmed)}. The name is {self.name}."
            )
        return (
            f"I have a {self.service} slot available {day} at "
            f"{spoken_time(self.offered_time)}. Does that work?"
        )

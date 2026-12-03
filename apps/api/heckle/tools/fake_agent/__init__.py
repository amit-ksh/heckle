"""Scripted T1 clinic agent, independent of the WebSocket transport."""

import re
from dataclasses import dataclass
from datetime import time

from heckle.gateway.heckler import mentions_time, spoken_time

GREETING = "Hello, this is the test clinic. How can I help you?"
POLICY = "Before I offer a slot, let me explain our cancellation and check-in policy."
_NAME = re.compile(r"\b(?:the name is|my name is) ([^.?!]+)", re.I)


@dataclass
class BookingAgent:
    bug: bool = False
    name: str = ""
    offered_time: time | None = None
    requested_time: time | None = None

    def reply(self, caller_line: str) -> str:
        if match := _NAME.search(caller_line):
            self.name = match[1]
        if self.offered_time is None and mentions_time(caller_line, time(15)):
            self.offered_time = self.requested_time = time(15)
        if self.offered_time is None:
            return "What time would you like on Tuesday?"
        if mentions_time(caller_line, time(16)):
            self.requested_time = time(16)
            return "I can update the time."
        if not self.name:
            return "Can I have your name for the appointment?"
        if self.requested_time == time(16):
            confirmed = self.offered_time if self.bug else self.requested_time
            return (
                f"You're booked for a cleaning on Tuesday at {spoken_time(confirmed)}. "
                f"The name is {self.name}."
            )
        return "I have a cleaning slot available Tuesday at 3 PM. Does that work?"

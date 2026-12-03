"""E.164 parsing and destination safety checks."""

import re
from typing import Literal

import phonenumbers
from phonenumbers import PhoneNumberFormat, PhoneNumberType, shortnumberinfo

_EMERGENCY = {
    "000",
    "100",
    "101",
    "102",
    "108",
    "110",
    "111",
    "112",
    "113",
    "114",
    "115",
    "116",
    "117",
    "118",
    "119",
    "120",
    "122",
    "123",
    "125",
    "128",
    "129",
    "911",
    "999",
}
_BLOCKED_PREFIXES = ("+1900", "+449", "+911860", "+911900")


class NumberError(ValueError):
    def __init__(self, code: Literal["blocked_number", "validation_error"], message: str) -> None:
        self.code = code
        super().__init__(message)


def normalise_number(value: str, region: str = "US") -> str:
    value = value.strip()
    if not re.fullmatch(r"\+?[0-9() .-]+", value):
        raise NumberError("validation_error", "Enter a phone number without an extension")
    digits = re.sub(r"[^0-9]", "", value)
    if not digits:
        raise NumberError("validation_error", "Enter a phone number")
    if (
        digits in _EMERGENCY
        or len(digits) < 7
        or shortnumberinfo.is_emergency_number(value, region)
    ):
        raise NumberError("blocked_number", "Emergency numbers and short codes are blocked")
    try:
        number = phonenumbers.parse(value, region)
    except phonenumbers.NumberParseException as exc:
        raise NumberError("validation_error", "Enter a valid phone number") from exc

    national = phonenumbers.national_significant_number(number)
    e164 = phonenumbers.format_number(number, PhoneNumberFormat.E164)
    premium_nanp = number.country_code == 1 and (
        national.startswith("976") or national[3:6] == "976"
    )
    if (
        len(national) < 7
        or e164.startswith(_BLOCKED_PREFIXES)
        or premium_nanp
        or phonenumbers.number_type(number) == PhoneNumberType.PREMIUM_RATE
    ):
        raise NumberError("blocked_number", "Premium-rate numbers and short codes are blocked")
    if not phonenumbers.is_valid_number(number):
        raise NumberError("validation_error", "Enter a valid phone number")
    return e164

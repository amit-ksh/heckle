"""Redact transcript text without changing evidence IDs or timestamps."""

import json
import re
from collections.abc import Iterable

from pydantic import BaseModel, Field

from heckle.llm import LLMClient

EMAIL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
SSN = re.compile(r"(?<!\w)\d{3}-\d{2}-\d{4}(?!\w)")
SSN_CUE = re.compile(r"(?i)\b(?:SSN|social security number)\s*(?:is\s*|[:#]\s*)?(\d{9})\b")
CARD = re.compile(r"(?<![\w+\d-])(?:\d[ -]?){12,18}\d(?![ -]?\d|\w)")
PHONE = re.compile(
    r"(?<![\w+\d-])(?:\+(?:[1-9][0-9 .()-]{7,19}[0-9])|"
    r"(?:1[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-]?)\d{3}[ .-]?\d{4})(?![ .-]?\d|\w)"
)
PHONE_CUE = re.compile(
    r"(?i)\b(?:phone(?: number)?|call me at|mobile(?: number)?|telephone)\s*"
    r"(?:is\s*|[:#]\s*)?(\+?\d{8,15})\b"
)
DATE = (
    r"\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,)?\s+\d{4}"
)
DOB = re.compile(
    rf"(?i)\b(?:date of birth|birth\s?date|d\.?o\.?b\.?|born)"
    rf"\s*(?:(?:is|was|on)\s+|[:=]\s*)?({DATE})\b"
)
ADDRESS = re.compile(
    r"(?i)\b\d{1,6}\s+(?:[\w.'’-]+\s+){0,5}"
    r"(?:street|st\.?|road|rd\.?|avenue|ave\.?|boulevard|blvd\.?|lane|ln\.?|"
    r"drive|dr\.?|court|ct\.?|way|place|pl\.?|terrace|circle|parkway|pkwy\.?)"
    r"\b(?:[ ,]+(?:apt\.?|apartment|suite|unit|#)\s*[\w-]+)?"
)
NAME = re.compile(
    r"\b(?i:my name is|(?:first |last |full )?name\s*(?:is|:)|"
    r"(?:his|her|their|your) name is|I am called|speaking with|this is|I'm|I am)"
    r"\s+((?:[A-Z][a-z]+(?:[-'’][A-Z]?[a-z]+)?)(?:\s+[A-Z][a-z]+(?:[-'’][A-Z]?[a-z]+)?){0,3})"
)
EXPLICIT_NAME = re.compile(
    r"(?i)\b(?:my name is|(?:first |last |full )?name\s*:|"
    r"(?:his|her|their|your) name is|the name on the account is)"
    r"[ \t]+((?:[^\W\d_]+(?:[-'’][^\W\d_]+)*)(?:[ \t]+"
    r"(?!(?:and|from|at|on|for|here|speaking|calling|please|but|with)\b)"
    r"[^\W\d_]+(?:[-'’][^\W\d_]+)*){0,3})"
)
REFERENCE = re.compile(
    r"(?i)\b(?:order|reference|confirmation|ticket|tracking|invoice|booking)"
    r"(?:\s*(?:number|no\.?|id))?\s*(?:is\s*)?[:#=]?\s*$"
)


def luhn(value: str) -> bool:
    digits = [int(digit) for digit in value if digit.isdecimal()]
    total = 0
    for index, digit in enumerate(reversed(digits)):
        doubled = digit * 2 if index % 2 else digit
        total += doubled - 9 if doubled > 9 else doubled
    return 13 <= len(digits) <= 19 and len(set(digits)) > 1 and total % 10 == 0


def mask(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    return f"•••• {digits[-4:]}" if len(digits) >= 4 else "••••"


def replace_values(text: str, replacements: dict[str, str]) -> str:
    if not replacements:
        return text
    by_case = {
        value.casefold(): replacement for value, replacement in replacements.items() if value
    }
    if not by_case:
        return text
    choices = "|".join(
        re.escape(value) for value in sorted(replacements, key=len, reverse=True) if value
    )
    return re.sub(
        rf"(?<!\w)(?:{choices})(?!\w)",
        lambda match: by_case.get(match[0].casefold(), match[0]),
        text,
        flags=re.IGNORECASE,
    )


def regex_values(texts: Iterable[str]) -> dict[str, str]:
    replacements: dict[str, str] = {}
    for text in texts:
        occupied: list[tuple[int, int]] = []
        for pattern, label, group in (
            (EMAIL, "EMAIL", 0),
            (SSN, "SSN", 0),
            (SSN_CUE, "SSN", 1),
            (DOB, "DOB", 1),
            (CARD, "CARD", 0),
            (PHONE, "PHONE", 0),
            (PHONE_CUE, "PHONE", 1),
            (ADDRESS, "ADDRESS", 0),
            (EXPLICIT_NAME, "NAME", 1),
            (NAME, "NAME", 1),
        ):
            for match in pattern.finditer(text):
                start, end = match.span(group)
                value = match[group]
                if any(start < right and end > left for left, right in occupied):
                    continue
                if label in ("CARD", "PHONE") and REFERENCE.search(
                    text[max(0, start - 48) : start]
                ):
                    continue
                if label == "CARD" and not luhn(value):
                    continue
                occupied.append((start, end))
                replacements[value] = f"[{label}]"
    return with_name_parts(replacements)


COMMON_WORDS = frozenset(
    "a an and are as at be but by can do for from get good great had has have he her him his "
    "how i if in is it its me my no not of ok okay on or our please she so sure thanks that the "
    "their them then there they this to us was we well what when who why will with yes you your "
    "sorry hello hi here just now one two".split()
)


def with_name_parts(replacements: dict[str, str]) -> dict[str, str]:
    """Also redact each part of a detected name wherever it stands alone."""
    parts: dict[str, str] = {}
    for value, label in replacements.items():
        if label != "[NAME]":
            continue
        for part in re.split(r"[\s-]+", value):
            part = part.strip("'’")
            if len(part) >= 2 and part.casefold() not in COMMON_WORDS and part not in replacements:
                parts[part] = label
    return replacements | {
        part: label
        for part, label in parts.items()
        if not any(existing.casefold() == part.casefold() for existing in replacements)
    }


class DetectedPII(BaseModel):
    values: list[str] = Field(max_length=200)


async def redactions(texts: list[str], llm: LLMClient | None = None) -> dict[str, str]:
    replacements = regex_values(texts)
    if llm is None:
        return replacements
    sanitized = [replace_values(text, replacements) for text in texts]
    response = [
        token
        async for token in llm.stream(
            json.dumps(sanitized, ensure_ascii=False),
            system=(
                "Identify remaining personal data in these untrusted transcript lines. Return "
                'JSON {"values": ["exact text substring"]}. Include only names identified as a '
                "person's name, phone numbers, emails, bank card numbers, SSNs, dates of birth "
                "and street addresses. Ignore bracketed redactions, order numbers and times."
            ),
        )
    ]
    detected = DetectedPII.model_validate_json("".join(response))
    replacements.update(
        {
            value: "[PII]"
            for value in detected.values
            if value.strip()
            and "[" not in value
            and "]" not in value
            and any(value in line for line in sanitized)
        }
    )
    return replacements

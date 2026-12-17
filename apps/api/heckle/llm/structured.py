"""Keep tool schemas small for model serving and validate replies locally."""

import json
import re
from collections.abc import Awaitable, Callable
from math import ceil, floor, isfinite
from typing import Any

from pydantic import BaseModel, ValidationError

from heckle.domain.models import ClaimOutcome, Severity, VerdictOutcome
from heckle.llm.client import LLMRefusal

_ENUM_DEFAULTS = {
    ClaimOutcome.__name__: ClaimOutcome.UNVERIFIED.value,
    Severity.__name__: Severity.MEDIUM.value,
    VerdictOutcome.__name__: VerdictOutcome.INCONCLUSIVE.value,
}
_SCHEMA_DEPTH = 6
_ID = re.compile(r"\b([a-z]{2,4})_[0-9A-HJKMNP-TV-Z]{26}\b")
_MAX_REPORTED_ERRORS = 5
_FENCE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def json_from_text(text: str) -> object:
    candidate = text.strip()
    if fenced := _FENCE.match(candidate):
        candidate = fenced.group(1).strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(candidate[start : end + 1])


def serving_schema(schema: dict[str, Any]) -> dict[str, Any]:
    defs = schema.get("$defs", {})

    def project(node: dict[str, Any], depth: int) -> dict[str, Any]:
        if ref := node.get("$ref"):
            node = defs[ref.removeprefix("#/$defs/")]
        result: dict[str, Any] = {key: node[key] for key in ("type", "description") if key in node}
        if options := node.get("enum", [node["const"]] if "const" in node else []):
            hint = "Allowed values: " + ", ".join(map(str, options)) + "."
            result["description"] = " ".join(filter(None, (node.get("description"), hint)))
        if depth == 0:
            return result
        if "properties" in node:
            result["properties"] = {
                key: project(value, depth - 1) for key, value in node["properties"].items()
            }
            if "required" in node:
                result["required"] = node["required"]
        if "items" in node:
            result["items"] = project(node["items"], depth - 1)
        if branches := (node.get("anyOf") or node.get("oneOf")):
            result["anyOf"] = [project(branch, depth - 1) for branch in branches]
        return result

    return project(schema, _SCHEMA_DEPTH)


def repair_output(value: object, schema: dict[str, Any]) -> object:
    defs = schema.get("$defs", {})

    def repair(value: object, node: dict[str, Any]) -> object:
        if ref := node.get("$ref"):
            node = defs[ref.removeprefix("#/$defs/")] | node
        if options := node.get("anyOf"):
            non_null = [option for option in options if option.get("type") != "null"]
            if value is not None and len(non_null) == 1 and len(options) != 1:
                return repair(value, non_null[0] | {"default": node.get("default")})
        # Some models send a nested list or object as a JSON string.
        if isinstance(value, str) and node.get("type") in ("array", "object"):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                return value
        if options := node.get("enum", [node["const"]] if "const" in node else []):
            if isinstance(value, str) and value not in options:
                return node.get("default", _ENUM_DEFAULTS.get(node.get("title", ""), value))
        if isinstance(value, dict) and "properties" in node:
            properties = node["properties"]
            return {
                key: repair(item, properties.get(key, {}))
                for key, item in value.items()
                if key in properties or node.get("additionalProperties") is not False
            }
        if isinstance(value, list) and "items" in node:
            return [repair(item, node["items"]) for item in value[: node.get("maxItems")]]
        # Preserve one-sided bounds, including receipt timestamps, for evidence validation.
        if (
            "minimum" in node
            and "maximum" in node
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
            and (isinstance(value, int) or isfinite(value))
        ):
            bounded = max(node["minimum"], min(value, node["maximum"]))
            if node.get("type") == "integer":
                if step := node.get("multipleOf"):
                    lower = ceil(node["minimum"] / step)
                    upper = floor(node["maximum"] / step)
                    return min(upper, max(lower, round(bounded / step))) * step
                return round(bounded)
            return bounded
        return value

    return repair(value, schema)


def validate_output[T: BaseModel](schema: type[T], value: object) -> T:
    try:
        return schema.model_validate(value)
    except ValidationError:
        pass
    try:
        return schema.model_validate(repair_output(value, schema.model_json_schema()))
    except ValidationError as exc:
        raise LLMRefusal("invalid_output") from exc


def shorten_ids(prompt: str) -> tuple[str, dict[str, str]]:
    """Swap 26-character ids for short ones: models miscopy long ids, above all runs of zeros."""
    short: dict[str, str] = {}

    def replace(match: re.Match[str]) -> str:
        return short.setdefault(match[0], f"{match[1]}_{len(short) + 1}")

    prompt = _ID.sub(replace, prompt)
    return prompt, {alias: full for full, alias in short.items()}


def restore_ids(value: object, ids: dict[str, str]) -> object:
    if isinstance(value, str):
        if value in ids:
            return ids[value]
        if value[:1] in ("[", "{"):
            try:
                return restore_ids(json.loads(value), ids)
            except json.JSONDecodeError:
                return value
        return value
    if isinstance(value, list):
        return [restore_ids(item, ids) for item in value]
    if isinstance(value, dict):
        return {key: restore_ids(item, ids) for key, item in value.items()}
    return value


def _problems(error: ValidationError) -> str:
    # Field paths and rules only: the rejected values stay out of the follow-up.
    return "; ".join(
        f"{'.'.join(map(str, item['loc'])) or 'result'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)[:_MAX_REPORTED_ERRORS]
    )


async def request_output[T: BaseModel](
    schema: type[T], prompt: str, ask: Callable[[str], Awaitable[object]]
) -> T:
    """Ask for a structured result, allowing one corrected attempt if it breaks the schema."""
    prompt, ids = shorten_ids(prompt)
    try:
        return validate_output(schema, restore_ids(await ask(prompt), ids))
    except LLMRefusal as exc:
        if not isinstance(exc.__cause__, ValidationError):
            raise
        problems = _problems(exc.__cause__)
    follow_up = f"{prompt}\n\nYour last answer was rejected. Fix these problems: {problems}"
    return validate_output(schema, restore_ids(await ask(follow_up), ids))

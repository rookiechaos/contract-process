from __future__ import annotations

import json
import math
from typing import Any


def dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def loads(value: str | bytes) -> Any:
    parsed = json.loads(value, parse_constant=_reject_constant)
    _validate(parsed, 0)
    return parsed


def _reject_constant(value: str) -> None:
    raise ValueError(f"invalid_json_constant_{value}")


def _validate(value: Any, depth: int) -> None:
    if depth > 40:
        raise ValueError("json_nesting_limit_exceeded")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("json_non_finite_number")
    if isinstance(value, str) and any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError("json_invalid_unicode")
    if isinstance(value, list):
        for item in value:
            _validate(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("json_key_not_string")
            _validate(key, depth + 1)
            _validate(item, depth + 1)

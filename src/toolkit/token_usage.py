"""Validate Codex token counters for native execution and rollout imports."""

FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens", "total_tokens")


def counters(raw):
    if not isinstance(raw, dict):
        raise ValueError("Missing or invalid token counters")
    result = {}
    for key in FIELDS:
        value = raw.get(key)
        if value is None and key not in FIELDS[:2]:
            continue
        if type(value) is not int or value < 0:
            raise ValueError(f"Missing or invalid {key}")
        result[key] = value
    total = result["input_tokens"] + result["output_tokens"]
    if not total or result.setdefault("total_tokens", total) != total:
        raise ValueError("Empty usage or inconsistent total_tokens")
    for subset, parent in zip(FIELDS[2:4], FIELDS[:2]):
        if subset in result and result[subset] > result[parent]:
            raise ValueError(f"{subset} exceeds {parent}")
    return result

"""Validate decoded v1 documents against trusted checkout resources."""

from functools import cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator, SchemaError

VERSION = 1
_ROOT = Path(__file__).resolve().parent / "schemas" / "v1"
_BASE = "https://engineering-agent-skills.invalid/factory/v1/"
_FILES = {"Factory": "factory.json", "Team": "team.json", "Project": "project.json"}


def _resource(name):
    if name not in (*_FILES.values(), "common.json"):
        raise ValueError("unknown schema resource")
    path = _ROOT / name
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("untrusted schema resource")
    schema = json.loads(path.read_text(encoding="utf-8"))
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        raise ValueError(f"invalid bundled schema {name}") from None
    if (not isinstance(schema, dict) or schema.get("$id") != _BASE + name
            or schema.get("$schema") != Draft202012Validator.META_SCHEMA["$id"]):
        raise ValueError(f"unsupported schema identifier or draft in {name}")
    if "$ref" in schema or "$dynamicRef" in schema:
        raise ValueError("unsupported root schema reference")
    return schema


def _localize(node, references):
    """Reduce the allowlisted sibling pointers to fragments before validation."""
    if isinstance(node, list):
        for item in node:
            _localize(item, references)
    elif isinstance(node, dict):
        if "$id" in node or "$schema" in node or "$dynamicRef" in node:
            raise ValueError("unexpected schema resource or dynamic reference")
        if "$ref" in node:
            if node["$ref"] not in references:
                raise ValueError("unsupported schema reference")
            node["$ref"] = references[node["$ref"]]
        for item in node.values():
            _localize(item, references)


@cache
def _validators():
    common = _resource("common.json")
    if set(common) != {"$schema", "$id", "$defs"} or not common["$defs"]:
        raise ValueError("invalid shared schema")
    definitions = common["$defs"]
    pointers = {f"#/$defs/{key}" for key in definitions}
    if any(not key.isidentifier() for key in definitions):
        raise ValueError("invalid schema definition name")
    _localize(definitions, {pointer: pointer for pointer in pointers})
    siblings = {"common.json" + pointer: pointer for pointer in pointers}
    validators = {}
    for kind, name in _FILES.items():
        schema = _resource(name)
        if "$defs" in schema:
            raise ValueError("unexpected local definitions")
        for item in schema.values():
            _localize(item, siblings)
        schema["$defs"] = definitions
        validators[kind] = Draft202012Validator(schema)
    return validators


def validate(data, kind):
    if kind not in _FILES:
        raise ValueError("unsupported configuration kind")
    error = next(_validators()[kind].iter_errors(data), None)
    if error is None:
        return
    # Only declared properties and array indices can occur on these schema paths.
    path = "$" + "".join(f"[{item}]" if isinstance(item, int) else f".{item}"
                         for item in error.absolute_path)
    rule = error.validator
    expected = error.validator_value
    if rule == "required":
        missing = next(key for key in expected if key not in error.instance)
        detail = f"missing {missing}"
    elif rule == "additionalProperties":
        detail = "unexpected property, use only the expected fields"
    elif rule == "type":
        detail = "expected nonempty text" if expected == "string" else f"expected {expected}"
    elif rule == "pattern":
        detail = ("expected a literal relative path" if "maxLength" in error.schema
                  else "invalid identifier")
    elif rule == "uniqueItems":
        detail = "duplicate entries"
    elif rule == "contains":
        detail = "independent-verification required"
    else:
        detail = f"expected {rule} {expected}"
    raise ValueError(f"{kind} {path} ({rule}): {detail}")

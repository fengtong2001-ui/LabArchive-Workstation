#!/usr/bin/env python3
"""Minimal JSON Schema (draft 2020-12 subset) validator using only the Python standard library.

Supports the keywords used by contracts/schemas/pact-v1.schema.json:
$ref (local #/$defs/...), type, const, enum, required, properties, additionalProperties,
items, minItems, maxItems, minLength, maxLength, pattern, minimum, maximum,
oneOf, anyOf, allOf, not. Unknown annotation keywords ($schema, $id, title, ...) are ignored.
"""
from __future__ import annotations

import re


class SchemaError(Exception):
    pass


def resolve_ref(root, ref):
    if not ref.startswith("#/"):
        raise SchemaError(f"only local refs are supported: {ref}")
    cur = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(cur, dict) or part not in cur:
            raise SchemaError(f"unresolved $ref: {ref}")
        cur = cur[part]
    return cur


def type_ok(instance, t):
    if t == "object":
        return isinstance(instance, dict)
    if t == "array":
        return isinstance(instance, list)
    if t == "string":
        return isinstance(instance, str)
    if t == "boolean":
        return isinstance(instance, bool)
    if t == "null":
        return instance is None
    if t == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if t == "number":
        return isinstance(instance, (int, float)) and not isinstance(instance, bool)
    raise SchemaError(f"unknown type keyword: {t}")


def validate(instance, schema, root=None, path="$"):
    """Return a list of human-readable validation error strings (empty means valid)."""
    if root is None:
        root = schema
    errors = []
    if schema is True or schema == {}:
        return errors
    if schema is False:
        return [f"{path}: schema is false"]
    if not isinstance(schema, dict):
        raise SchemaError(f"{path}: invalid schema node")

    if "$ref" in schema:
        return validate(instance, resolve_ref(root, schema["$ref"]), root, path)

    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(type_ok(instance, t) for t in types):
            errors.append(f"{path}: expected type {types}, got {type(instance).__name__}")
            return errors

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value {instance!r} not in enum {schema['enum']}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: string length {len(instance)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: string length {len(instance)} > maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: string {instance!r} does not match pattern {schema['pattern']}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: value {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: value {instance} > maximum {schema['maximum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: array length {len(instance)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: array length {len(instance)} > maxItems {schema['maxItems']}")
        if "items" in schema:
            for i, item in enumerate(instance):
                errors.extend(validate(item, schema["items"], root, f"{path}[{i}]"))

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing required property {key!r}")
        props = schema.get("properties", {})
        for key, subschema in props.items():
            if key in instance:
                errors.extend(validate(instance[key], subschema, root, f"{path}.{key}"))
        addl = schema.get("additionalProperties", True)
        for key, val in instance.items():
            if key in props:
                continue
            if addl is False:
                errors.append(f"{path}: additional property {key!r} is not allowed")
            elif isinstance(addl, dict):
                errors.extend(validate(val, addl, root, f"{path}.{key}"))

    if "oneOf" in schema:
        matches = 0
        branch_msgs = []
        for i, sub in enumerate(schema["oneOf"]):
            sub_errs = validate(instance, sub, root, path)
            if not sub_errs:
                matches += 1
            else:
                branch_msgs.append(f"branch {i}: {sub_errs[0]}")
        if matches != 1:
            errors.append(f"{path}: oneOf matched {matches} branches (expected 1): {branch_msgs}")

    if "anyOf" in schema:
        if not any(not validate(instance, sub, root, path) for sub in schema["anyOf"]):
            errors.append(f"{path}: anyOf matched no branch")

    if "allOf" in schema:
        for sub in schema["allOf"]:
            errors.extend(validate(instance, sub, root, path))

    if "not" in schema:
        if not validate(instance, schema["not"], root, path):
            errors.append(f"{path}: matched forbidden 'not' schema")

    return errors

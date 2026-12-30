"""Canonical JSON, payload digests, and JSON safe value shaping.

The fare journal, the event log, and the database payload column all
need one stable byte representation of a record. This module owns
that representation so hashes agree across modules.
"""

import hashlib
import json
import math

REDACTED_KEYS = {"secret", "token", "authorization", "api_key"}


def sanitize_for_json(value):
    """Return a copy that strict JSON encoders and jsonb accept.

    Non finite floats become their string names, tuples become lists,
    dict keys become strings, and nested structures are copied so the
    caller keeps ownership of the original object.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return value
    if isinstance(value, dict):
        return {str(key): sanitize_for_json(item)
                for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [sanitize_for_json(item) for item in value]
    return str(value)


def canonical_json(value):
    """Deterministic JSON text with sorted keys and tight spacing."""
    return json.dumps(sanitize_for_json(value), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)


def digest_payload(value):
    """SHA 256 hex digest of the canonical JSON form."""
    raw = canonical_json(value).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def short_digest(value, length=16):
    return digest_payload(value)[:length]


def redact(value):
    """Copy a structure with credential shaped fields masked."""
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower() in REDACTED_KEYS:
                cleaned[key] = "***"
            else:
                cleaned[key] = redact(item)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def parse_json_body(raw):
    """Parse a request body. Empty input reads as an empty object."""
    if raw is None or raw == b"" or raw == "":
        return {}
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


def encode_json_body(value):
    return canonical_json(value).encode("utf-8")


def flatten_record(record, prefix=""):
    """Flatten nested dicts into dotted keys for log style output."""
    flat = {}
    for key, item in record.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            flat.update(flatten_record(item, name))
        else:
            flat[name] = item
    return flat

"""Request shape checks for the HTTP surface.

These helpers check that fields exist and carry the right primitive
type before a handler reads them. Domain rules stay with the domain
modules that own them.
"""


class ShapeError(ValueError):
    """A request body is missing a field or carries a wrong type."""

    def __init__(self, field, problem):
        super().__init__(f"{field}: {problem}")
        self.field = field
        self.problem = problem

    def as_payload(self):
        return {"status": "invalid_request", "field": self.field,
                "problem": self.problem}


def require_fields(body, fields):
    if not isinstance(body, dict):
        raise ShapeError("body", "must be an object")
    for field in fields:
        if body.get(field) is None:
            raise ShapeError(field, "is required")
    return body


def as_text_id(body, field):
    value = body.get(field)
    if value is None or str(value).strip() == "":
        raise ShapeError(field, "is required")
    return str(value)


def as_int(body, field):
    value = body.get(field)
    if isinstance(value, bool) or value is None:
        raise ShapeError(field, "must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ShapeError(field, "must be an integer") from None


def as_number(body, field):
    value = body.get(field)
    if isinstance(value, bool) or value is None:
        raise ShapeError(field, "must be a number")
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ShapeError(field, "must be a number") from None


def optional_int(body, field, fallback):
    if body.get(field) is None:
        return fallback
    return as_int(body, field)


def header_value(headers, name):
    """Case insensitive header lookup over a plain mapping."""
    if not headers:
        return None
    lowered = name.lower()
    for key, value in headers.items():
        if str(key).lower() == lowered:
            return value
    return None


def parse_pagination(query):
    """Limit and offset from query parameters with sane bounds."""
    limit = query.get("limit", ["50"])
    offset = query.get("offset", ["0"])
    try:
        limit_value = int(limit[0]) if isinstance(limit, list) else int(limit)
        offset_value = (int(offset[0]) if isinstance(offset, list)
                        else int(offset))
    except (TypeError, ValueError):
        raise ShapeError("pagination", "must be integers") from None
    return max(1, min(500, limit_value)), max(0, offset_value)


def clean_label(text, max_length=80):
    cleaned = " ".join(str(text).split())
    return cleaned[:max_length]

from datetime import datetime, timezone


def parse_agora_datetime(value):
    """Parse an ISO 8601 timestamp from Agora into Odoo's naive UTC format."""
    if value in (None, ""):
        return False
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        value = value.strip()
        if not value:
            return False
        if value.endswith(("Z", "z")):
            value = value[:-1] + "+00:00"
        parsed = datetime.fromisoformat(value)
    else:
        raise TypeError("Agora timestamp must be an ISO 8601 string")

    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed

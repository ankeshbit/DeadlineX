"""HMAC-signed keyset cursor pagination utilities."""

import base64
import hashlib
import hmac
import json
from typing import Any

from app.core.errors import BadRequestError


def encode_cursor(payload: dict[str, Any], secret: str) -> str:
    """Encode a keyset payload as an HMAC-SHA256 signed base64url cursor."""
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


MAX_CURSOR_LENGTH = 2048


def decode_cursor(cursor: str, secret: str) -> dict[str, Any]:
    """Verify and decode a signed cursor, raising BadRequestError if invalid or tampered."""
    if (
        not isinstance(cursor, str)
        or not cursor
        or len(cursor) > MAX_CURSOR_LENGTH
        or not cursor.isascii()
    ):
        raise BadRequestError("Malformed pagination cursor", code="bad_request")

    parts = cursor.split(".", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise BadRequestError("Malformed pagination cursor", code="bad_request")

    encoded, provided_sig = parts
    expected_sig_bytes = (
        hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256)
        .hexdigest()
        .encode("ascii")
    )
    if not hmac.compare_digest(provided_sig.encode("ascii"), expected_sig_bytes):
        raise BadRequestError("Invalid pagination cursor signature", code="bad_request")

    padding = "=" * (-len(encoded) % 4)
    try:
        raw = base64.urlsafe_b64decode(encoded + padding)
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise BadRequestError("Corrupted pagination cursor", code="bad_request") from exc

    if not isinstance(data, dict):
        raise BadRequestError("Invalid pagination cursor payload", code="bad_request")
    return data

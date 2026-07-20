"""Utilities for sanitizing assistant responses before delivery."""

import re

DOUBLE_ASTERISK_PATTERN = re.compile(r"\*{2,}")


def sanitize_response_for_whatsapp(message: str) -> str:
    """Normalize Markdown asterisk runs to WhatsApp-compatible emphasis."""
    return DOUBLE_ASTERISK_PATTERN.sub("*", message)

"""Shared filename-casing helper for Scripts/Task-Cleanup and future scripts."""
import re

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def to_snake_pascal_case(text: str) -> str:
    """Split on any run of non-alphanumeric characters, capitalize each word,
    and join with underscores. Purely numeric tokens are left as-is.

    "standing idle looking ver. 1" -> "Standing_Idle_Looking_Ver_1"
    """
    tokens = _TOKEN_RE.findall(text)
    if not tokens:
        return text
    return "_".join(token if token.isdigit() else token.capitalize() for token in tokens)

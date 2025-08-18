"""
Lightweight JSON sanitizer to make LLM JSON-ish outputs parseable.

Applies conservative, order-safe normalizations:
- Strip markdown fences ```/```json, remove leading/trailing noise
- Replace smart quotes with ASCII quotes
- Normalize Python booleans/None to JSON booleans/null
- Remove trailing commas before } or ]
- Remove common ellipses (… and ...)
- Balance braces/brackets if slightly unbalanced (best-effort)
- Fallback: extract largest {...} or [...] block
"""
from __future__ import annotations

import re
from typing import Tuple


_OPEN_FENCE_RE = re.compile(r"^```(?:json)?\s*", re.IGNORECASE)
_CLOSE_FENCE_RE = re.compile(r"```\s*$")


def _strip_fences(text: str) -> str:
    t = text.strip()
    t = _OPEN_FENCE_RE.sub("", t)
    t = _CLOSE_FENCE_RE.sub("", t)
    return t.strip()


def _smart_quotes_to_ascii(text: str) -> str:
    # Replace common smart quotes and dashes
    return (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )


def _remove_trailing_commas(text: str) -> str:
    # Remove trailing commas like , } or , ]
    return re.sub(r",\s*([}\]])", r"\1", text)


def _normalize_bools_none(text: str) -> str:
    text = re.sub(r"\bTrue\b", "true", text)
    text = re.sub(r"\bFalse\b", "false", text)
    text = re.sub(r"\bNone\b", "null", text)
    return text


def _remove_ellipses(text: str) -> str:
    return text.replace("…", "").replace("...", "")


def _balance_brackets(text: str) -> str:
    # Best-effort balancing for braces and brackets
    def balance(s: str, open_ch: str, close_ch: str) -> str:
        open_count = s.count(open_ch)
        close_count = s.count(close_ch)
        if open_count > close_count:
            s = s + (close_ch * (open_count - close_count))
        elif close_count > open_count:
            # Prepend missing opens (rare but cheap)
            s = (open_ch * (close_count - open_count)) + s
        return s

    text = balance(text, "{", "}")
    text = balance(text, "[", "]")
    return text


def _extract_largest_json_block(text: str) -> Tuple[str, bool]:
    # Try to find the largest {...} block, else [...] block
    idx_open = text.find("{")
    idx_close = text.rfind("}")
    if idx_open != -1 and idx_close != -1 and idx_close > idx_open:
        return text[idx_open : idx_close + 1].strip(), True
    idx_open = text.find("[")
    idx_close = text.rfind("]")
    if idx_open != -1 and idx_close != -1 and idx_close > idx_open:
        return text[idx_open : idx_close + 1].strip(), True
    return text.strip(), False


def sanitize_jsonish(text: str) -> str:
    if not isinstance(text, str):
        return text
    t = _strip_fences(text)
    t = _smart_quotes_to_ascii(t)
    t = _remove_ellipses(t)
    t = _normalize_bools_none(t)
    t = _remove_trailing_commas(t)
    # Try to balance brackets conservatively
    t = _balance_brackets(t)

    # If still clearly non-JSON, extract largest block
    cleaned, extracted = _extract_largest_json_block(t)
    if extracted:
        cleaned = _remove_trailing_commas(cleaned)
        cleaned = _balance_brackets(cleaned)
    return cleaned.strip()



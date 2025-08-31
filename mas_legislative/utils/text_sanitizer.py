import re
import unicodedata
import os
from typing import Tuple


_RESERVED_TOKENS = [
    "§§",
    "GG",
    "EU",
    "AEUV",
    "TFEU",
    "BVerfG",
    "BVerwG",
    "BGH",
    "ECLI",
    "CELEX",
]


def _protect_reserved(text: str) -> Tuple[str, dict]:
    placeholders = {}
    for i, tok in enumerate(_RESERVED_TOKENS):
        ph = f"__PLH_{i}__"
        placeholders[ph] = tok
        text = text.replace(tok, ph)
    return text, placeholders


def _restore_reserved(text: str, placeholders: dict) -> str:
    for ph, tok in placeholders.items():
        text = text.replace(ph, tok)
    return text


def _doubled_rate(s: str) -> float:
    if not s:
        return 0.0
    doubles = 0
    total_pairs = 0
    prev = None
    for ch in s:
        if prev is not None:
            total_pairs += 1
            if ch == prev and ch.isalpha():
                doubles += 1
        prev = ch
    return (doubles / total_pairs) if total_pairs else 0.0


def dedupe_repeated_characters(text: str) -> str:
    """Collapse repeated alphabetic characters globally with safeguards for reserved tokens.

    Important: Only collapse letters to avoid corrupting placeholders like __PLH_2__.
    """
    protected, mapping = _protect_reserved(text)
    collapsed = re.sub(r"([A-Za-zÄÖÜäöüß])\1+", r"\1", protected)
    return _restore_reserved(collapsed, mapping)


def sanitize_text_for_search(text: str) -> str:
    """Sanitize noisy PDF text for retrieval/web queries.

    - Unicode NFKC
    - Remove hyphenation at line breaks
    - Collapse whitespace
    - If many doubled letters → collapse repeats (preserving reserved tokens)
    """
    if not text:
        return text
    t = unicodedata.normalize("NFKC", text)
    # remove common hyphenation patterns: '-\n', '¬\n'
    t = re.sub(r"-\s*\n", "", t)
    t = re.sub(r"\u00AC\s*\n", "", t)  # soft hyphen-like
    # collapse newlines to spaces conservatively
    t = re.sub(r"\s+", " ", t).strip()
    if _doubled_rate(t) > 0.15:
        t = dedupe_repeated_characters(t)
    return t


def sanitize_query(query: str, max_len: int = 360) -> str:
    q = sanitize_text_for_search(query or "")
    # remove common BMJ/BMJ-Portal headers/footers
    try:
        import re
        # Drop lines starting with known boilerplate tokens
        q = re.sub(r"(?:^|\n)(?:Ein Service\b.*|Bundesministerium der Justiz.*|Gesetze im Internet.*|www\.gesetze-im-internet\.de.*)(?:\n|$)", " ", q, flags=re.IGNORECASE)
        q = re.sub(r"(?:^|\n)(?:\*\*Kein Ersatz.*Rechtsberatung\*\*).*", " ", q, flags=re.IGNORECASE)
        # Collapse duplicated tokens (e.g., 'KSG KSG' → 'KSG')
        tokens = [t for t in re.split(r"\s+", q) if t]
        deduped = []
        seen_pair = None
        for t in tokens:
            key = t.lower()
            if seen_pair == key:
                continue
            deduped.append(t)
            seen_pair = key
        q = " "+" ".join(deduped)+" "
        # Remove repeated law-hint patterns like '(KSG) KSG'
        q = re.sub(r"\(\s*([A-ZÄÖÜ]{2,})\s*\)\s*\1\b", r"(\1)", q)
        q = re.sub(r"\b([A-ZÄÖÜ]{2,})\s+\1\b", r"\1", q)
        # Clean leftover multiple spaces
        q = re.sub(r"\s+", " ", q).strip()
    except Exception:
        q = q.replace("\n", " ").strip()
    if len(q) > max_len:
        q = q[:max_len]
    return q



def _line_doubled_rate(line: str) -> float:
    """Compute duplication rate per line (fraction of adjacent identical alpha chars)."""
    if not line:
        return 0.0
    doubles = 0
    total_pairs = 0
    prev = None
    for ch in line:
        if prev is not None:
            total_pairs += 1
            if ch == prev and ch.isalpha():
                doubles += 1
        prev = ch
    return (doubles / total_pairs) if total_pairs else 0.0


def _halve_overlay_pairs(line: str) -> str:
    """Reduce overlay-doubled glyph streams by taking every second character.

    Assumes typical pattern s = aabbcc... for most letters. This preserves intended
    double letters like 'ss' which appear as 'ssss' in overlay (result 'ss').
    """
    if not line:
        return line
    return ''.join(line[i] for i in range(0, len(line), 2))


def sanitize_pdf_text(text: str) -> str:
    """Aggressive but safe sanitizer for PDF-ingested text.

    Strategy:
    - Unicode NFKC
    - Remove hyphenations across line breaks ("-\n")
    - For each line: if duplication rate > 0.6, collapse repeated characters in that line
    - Collapse excessive whitespace
    This targets PDFs with duplicated glyph overlays ("LLeeiittss…") while keeping normal text intact.
    """
    if not text:
        return text
    # Normalize and handle hyphenation first
    t = unicodedata.normalize("NFKC", text)
    # Remove hard hyphenation line breaks
    t = re.sub(r"-\s*\n", "", t)
    # Remove soft hyphen U+00AD (often inserted by OCR) at or before line breaks
    t = t.replace("\u00AD", "")
    # Also guard against the NOT SIGN U+00AC erroneously used as hyphenation marker
    t = re.sub(r"\u00AC\s*\n", "", t)
    # Strip zero-width characters that break tokenization
    t = t.replace("\u200B", "").replace("\u200C", "").replace("\u200D", "").replace("\uFEFF", "")

    lines = t.splitlines()
    cleaned_lines = []
    # Optional baseline toggle to disable aggressive overlay handling for experiments
    baseline_no_overlay_fix = os.getenv("BASELINE_NO_OVERLAY_FIX", "0") == "1"

    for line in lines:
        rate = _line_doubled_rate(line)
        if not baseline_no_overlay_fix:
            if rate > 0.6:
                # Strong indicator of overlay doubling → halve pairs
                line = _halve_overlay_pairs(line)
            elif rate > 0.2:
                # Moderate duplication → collapse repeated letters
                line = dedupe_repeated_characters(line)
        cleaned_lines.append(line)
    out = "\n".join(cleaned_lines)
    # Final whitespace normalization (preserve paragraph breaks lightly)
    out = re.sub(r"[ \t]+", " ", out)
    return out.strip()


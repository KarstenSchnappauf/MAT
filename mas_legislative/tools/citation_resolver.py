import re
from typing import List, Dict, Any
import itertools


PINPOINT_PATTERNS = [
    # Articles / Grundgesetz
    r"Art\.?\s*\d+[a-zA-Z]*\s*(GG|Grundgesetz)",
    r"Artikel\s*\d+[a-zA-Z]*\s*(GG|Grundgesetz)",
    r"(GG|Grundgesetz)\s*Art\.?\s*\d+[a-zA-Z]*",
    # Paragraphs (incl. letters, hyphens, and optional Abs./Satz)
    r"§{1,2}\s*\d+[a-zA-Z\-]*\s*(Abs\.?\s*\d+)?(\s*Satz\s*\d+)?",
    r"[A-ZÄÖÜ]{2,}[A-Z0-9\-]{0,}\s*§\s*\d+[a-zA-Z\-]*",  # e.g., BGB § 823, BKAG § 20k
    # Absätze / Sätze / Randnummern
    r"Abs\.?\s*\d+",
    r"S\.\s*\d+|Satz\s*\d+",
    # Randnummern (mehrere Varianten: Rn., Rdnr., Randnummer; Bereiche und ff.)
    r"Rn\.?\s*\d+(?:\s*(?:bis|-|–)\s*\d+)?(?:\s*ff\.?)*",
    r"Rdnr\.?\s*\d+(?:\s*(?:bis|-|–)\s*\d+)?",
    r"Randnummer\s*\d+(?:\s*(?:bis|-|–)\s*\d+)?",
    # EU norms
    r"Art\.?\s*\d+[a-zA-Z]*\s*(AEUV|TFEU|CFR)",
    r"(VO|Verordnung|RL|Richtlinie)\s*\(EU\)[^)\s]*\s*\d{4}/\d+",
    r"(Directive|Regulation)\s*\(EU\)\s*\d{4}/\d+\s*Art\.?\s*\d+[a-zA-Z]*",
    # Court identifiers (simple heuristics)
    # ECLI: erlauben Buchstaben/Ziffern/._:- in der Entscheidungs-ID
    r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+",
    r"(BVerfG|BGH|BVerwG|EuGH)\,?\s*(Urt\.|Urteil|Beschl\.|Beschluss).*?Az\.?\s*[A-Za-z0-9\s./-]+",
]


def extract_citations(text: str) -> List[str]:
    citations: List[str] = []
    for pattern in PINPOINT_PATTERNS:
        for m in re.finditer(pattern, text, flags=re.IGNORECASE):
            c = m.group(0).strip()
            if c not in citations:
                citations.append(c)
    return citations


def normalize_citation(c: str) -> str:
    """Lightweight normalization of common variants."""
    c_norm = c
    # unify whitespace and punctuation spacing
    c_norm = re.sub(r"\s+", " ", c_norm).strip()
    c_norm = c_norm.replace("Artikel", "Art.")
    c_norm = c_norm.replace("Grundgesetz", "GG")
    c_norm = c_norm.replace("Urteil", "Urt.").replace("Beschluss", "Beschl.")
    return c_norm


def resolve_and_normalize_citations(texts: List[str]) -> List[str]:
    """
    Given a list of textual inputs (issue, details, context), extract and normalize
    pinpoint citations, returning a unique list.
    """
    found: List[str] = []
    for t in texts:
        if not t:
            continue
        for c in extract_citations(t):
            n = normalize_citation(c)
            if n not in found:
                found.append(n)
    return found



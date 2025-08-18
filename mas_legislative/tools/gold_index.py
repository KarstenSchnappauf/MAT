from __future__ import annotations

import re
from typing import Dict, List, Any

from mas_legislative.tools.pdf_loader import load_pdf
import os


def load_gold_index(pdf_path: str) -> Dict[str, Any]:
    """Load and heuristically index a gold reference (PDF or Markdown/text).

    Returns a dict with keys:
    - text: full text
    - meta: {ecli, case_numbers, date}
    - leitsaetze: list[str]
    - tenor: str
    - paragraphs: list[str]
    """
    text = load_pdf(pdf_path)
    # If Markdown: derive minimal meta cues if present (e.g., KSG/TEHG) to bias matching
    try:
        if pdf_path and (pdf_path.endswith('.md') or pdf_path.endswith('.markdown')):
            # Attempt to infer a pseudo-ECLI or case marker from heading lines for robustness
            head = "\n".join(text.splitlines()[:40])
            if "BVerfG" in head and "ECLI:" not in head:
                # Add a generic BVerfG tag to meta to enable bridge tokens
                inferred = _extract_meta(head)
                if not inferred.get("ecli"):
                    inferred["ecli"] = "ECLI:DE:BVERFG:UNKNOWN:0000:MD"
                meta_hint = inferred
            else:
                meta_hint = {}
        else:
            meta_hint = {}
    except Exception:
        meta_hint = {}
    base_meta = _extract_meta(text)
    meta = {**base_meta, **meta_hint}
    leitsaetze = _extract_leitsaetze(text)
    tenor = _extract_tenor(text)
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    return {
        "text": text,
        "meta": meta,
        "leitsaetze": leitsaetze,
        "tenor": tenor,
        "paragraphs": paragraphs,
    }


def _extract_meta(text: str) -> Dict[str, str]:
    ecli_match = re.search(r"ECLI:[A-Z]{2}:[A-Za-z]+:[0-9]{4}:[A-Z0-9\.:-]+", text)
    case_match = re.search(r"\b1\s*BvR\s*[0-9]+/[0-9]{2}(?:\s*u\.\s*a\.)?", text)
    date_match = re.search(r"\b(\d{1,2}\.\s*[A-Za-zÄÖÜäöü]+\s*\d{4})\b", text)
    fundstelle_match = re.search(r"BVerfGE\s+\d+\s*,\s*\d+", text)
    return {
        "ecli": ecli_match.group(0) if ecli_match else "",
        "case_numbers": case_match.group(0) if case_match else "",
        "date": date_match.group(0) if date_match else "",
        "fundstelle": fundstelle_match.group(0) if fundstelle_match else "",
    }


def _extract_leitsaetze(text: str) -> List[str]:
    # Heuristic: capture lines after a heading containing "Leitsätze" until next large gap
    lines = text.splitlines()
    out: List[str] = []
    in_block = False
    buf: List[str] = []
    for ln in lines:
        if not in_block and re.search(r"Leits[aä]tze", ln, re.IGNORECASE):
            in_block = True
            continue
        if in_block:
            if re.match(r"\s*\d+\s*\.", ln) or ln.strip():
                buf.append(ln.strip())
                # Stop after a reasonable length
                if len(" ".join(buf)) > 2000:
                    break
            else:
                break
    if buf:
        # Split by numbering "1." "2." etc.
        joined = "\n".join(buf)
        parts = re.split(r"\n\s*(?=\d+\.)", joined)
        out = [p.strip() for p in parts if p.strip()]
    return out


def _extract_tenor(text: str) -> str:
    # Heuristic: find a block containing "Tenor" or stereotypical formula keywords
    m = re.search(r"Tenor\s*\n([\s\S]{100,1500})\n\s*Gr[üu]nde", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    # Fallback: find a paragraph with typical formula verbs
    for para in text.split("\n\n"):
        if re.search(r"hat\s+.*\s+beschlossen|erkennt|wird\s+aufgehoben", para, re.IGNORECASE):
            if 80 < len(para) < 2000:
                return para.strip()
    return ""


def find_matches(gold_index: Dict[str, Any], query: str, max_hits: int = 3) -> List[Dict[str, Any]]:
    """Find paragraph-level matches in the gold text using simple heuristics.
    Returns list of {paragraph, score} sorted by score desc.
    """
    q = (query or "").strip()
    if not q:
        return []
    paras = gold_index.get("paragraphs", [])
    scored: List[Dict[str, Any]] = []
    terms = [t for t in re.split(r"\W+", q) if len(t) > 2]
    termset = set(t.lower() for t in terms)

    # Bias Keywords from BVerfG Klimabeschluss
    bias_keywords = [
        "art", "20a", "gg", "grundgesetz",
        "intertemporale", "freiheit", "freiheiten",
        "co2", "restbudget", "budget", "pfadpflicht", "emissionspfad",
        "generationen", "schonung", "vorsorge"
    ]
    bias_pairs = ["art 20a", "art. 20a gg", "artikel 20a gg"]
    rn_pattern = re.compile(r"\b(Rn\.?|Rdnr\.?|Randnummer)\s*\d+")

    for p in paras:
        pl = p.lower()
        score = sum(1 for t in termset if t in pl)
        # Apply biases
        if any(k in pl for k in bias_keywords):
            score += 2
        if any(bp in pl for bp in bias_pairs):
            score += 3
        if rn_pattern.search(p):
            score += 1
        if score:
            scored.append({"paragraph": p[:400], "score": float(score)})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:max_hits]



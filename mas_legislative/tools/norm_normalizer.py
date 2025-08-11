from typing import List, Dict, Any

def normalize_norm_refs_and_citations(finding: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize norm_refs and citations into stable forms expected by evaluation.
    - Ensures citations exist (fallback to norm_refs)
    - Standardizes GG/AEUV/§ formats lightly
    """
    data = dict(finding)
    refs: List[str] = []
    # collect refs
    for ref in data.get("norm_refs", []) or []:
        if isinstance(ref, dict):
            txt = ref.get("full_citation") or ref.get("law_name")
            if txt:
                refs.append(str(txt))
        else:
            txt = getattr(ref, "full_citation", None) or getattr(ref, "law_name", None)
            if txt:
                refs.append(str(txt))
    # normalize tokens (very light)
    normed = []
    for r in refs:
        t = r.replace("Art ", "Art. ").replace("Art.", "Art.")
        t = t.replace("GG ", " GG ").replace("AEUV", " AEUV")
        normed.append(t.strip())
    data["norm_refs"] = normed
    # citations fallback
    cits = data.get("citations") or []
    if not cits and normed:
        data["citations"] = normed[:2]
    return data

import re
from typing import List, Dict, Any, Union


_ABBREVIATIONS = {
    "Artikel": "Art.",
    "Grundgesetz": "GG",
}


def _normalize_synonyms(text: str) -> str:
    s = text
    for k, v in _ABBREVIATIONS.items():
        s = s.replace(k, v)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_citations_list(citations: List[str]) -> List[str]:
    out: List[str] = []
    for c in citations or []:
        if not isinstance(c, str):
            continue
        # Split multi-paragraph forms like "§§ 20k, 20l" → ["§ 20k", "§ 20l"]
        if c.strip().startswith("§§"):
            # extract the base symbol and split the rest by comma
            rest = c.strip()[2:].strip()
            parts = [p.strip().lstrip(",") for p in rest.split(",")]
            for p in parts:
                if not p:
                    continue
                out.append(_normalize_synonyms(f"§ {p}"))
            continue
        out.append(_normalize_synonyms(c))
    # de-duplicate preserving order
    seen = set()
    dedup: List[str] = []
    for x in out:
        if x not in seen:
            seen.add(x)
            dedup.append(x)
    return dedup


def normalize_norm_refs(norm_refs: List[Union[Dict[str, Any], str]]) -> List[str]:
    """Return normalized string list for norm refs (full_citation preferred)."""
    out: List[str] = []
    for ref in norm_refs or []:
        if isinstance(ref, dict):
            s = ref.get("full_citation") or ref.get("law_name") or ""
        else:
            s = getattr(ref, "full_citation", None) or getattr(ref, "law_name", None) or str(ref)
        if s:
            out.append(_normalize_synonyms(s))
    # de-duplicate
    seen = set()
    dedup: List[str] = []
    for x in out:
        if x not in seen:
            seen.add(x)
            dedup.append(x)
    return dedup


def looks_like_counter_norm(citations: List[str], normalized_refs: List[str]) -> bool:
    """
    Heuristic: consider 'concrete counter-norm' present if either norm_refs exist or
    citations contain typical law tokens.
    """
    if normalized_refs:
        return True
    joined = " ".join(citations).lower()
    tokens = ["art.", "§", "gg", "aeuv", "tfeu", "rl", "richtlinie", "vo", "verordnung", "bgb", "stgb"]
    return any(tok in joined for tok in tokens)



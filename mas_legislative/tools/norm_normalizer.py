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
        s = _normalize_synonyms(c)
        # Normalize common EU climate law tokens
        s = s.replace("NEKP", "NECP").replace("nekp", "NECP")
        s = s.replace("AEAs", "AEAs").replace("AEA", "AEAs")
        out.append(s)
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


# -----------------------------
# Anchor normalization (strict)
# -----------------------------
_RE_PAR = re.compile(r"^\s*§\s*([0-9]+[a-zA-Z]?)\s*(?:\((\d{1,2})\))?\s*(?:s(?:atz)?\.?\s*(\d{1,2}))?\s*$", re.IGNORECASE)
_RE_PAR_FLEX = re.compile(r"§\s*([0-9]+[a-zA-Z]?)|Abs\.?\s*(\d{1,2})|\(\s*(\d{1,2})\s*\)|S(?:atz|\.)\s*(\d{1,2})", re.IGNORECASE)
_RE_ART = re.compile(r"^\s*Art\.\s*([0-9]+[a-zA-Z]?)\s*(?:Abs\.?\s*(\d{1,2}))?\s*(?:S(?:atz|\.)\s*(\d{1,2}))?\s*$", re.IGNORECASE)


def normalize_anchor(cite: str) -> str:
    """Normalize compact or malformed anchors to a canonical German legal format.

    Rules:
    - § 24(2)s2 -> § 24 Abs. 2 Satz 2
    - §44s      -> § 44 (drop dangling 's')
    - Art. 41 Abs. 2 -> Art. 41 Abs. 2
    - Preserve unknown extras (law hints) by leaving them to callers to append.
    """
    if not cite or not isinstance(cite, str):
        return cite
    s = re.sub(r"\s+", " ", cite).strip()
    # Fast path: Article
    m_art = _RE_ART.match(s)
    if m_art:
        art, absn, satz = m_art.group(1), m_art.group(2), m_art.group(3)
        parts = [f"Art. {art}"]
        if absn:
            parts.append(f"Abs. {absn}")
        if satz:
            parts.append(f"Satz {satz}")
        return " ".join(parts)
    # Paragraph compact form
    m = _RE_PAR.match(s)
    if m:
        par, absn, satz = m.group(1), m.group(2), m.group(3)
        parts = [f"§ {par}"]
        if absn:
            parts.append(f"Abs. {absn}")
        if satz:
            parts.append(f"Satz {satz}")
        return " ".join(parts)
    # Flexible extraction from mixed tokens
    if "§" in s or s.lower().startswith("art"):
        par = absn = satz = None
        for g in _RE_PAR_FLEX.finditer(s):
            if g.group(1) and not par:
                par = g.group(1)
            if (g.group(2) or g.group(3)) and not absn:
                absn = (g.group(2) or g.group(3))
            if g.group(4) and not satz:
                satz = g.group(4)
        if par:
            parts = [f"§ {par}"]
            if absn:
                parts.append(f"Abs. {absn}")
            if satz:
                parts.append(f"Satz {satz}")
            return " ".join(parts)
    # Ensure that dangling '.. S 1' becomes 'Satz 1'
    s = re.sub(r"\bS\.?\s*(\d)\b", r"Satz \1", s)
    return s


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


# ===============================
# HdR Audit extractors (heuristic)
# ===============================

def extract_scope_block(text: str) -> Dict[str, Any]:
    """Extract a simple scope block (Adressaten/Gebiet/zeitlich/sachlich) from text."""
    s = (text or "")
    out: Dict[str, Any] = {}
    try:
        import re
        # Adressaten
        adr = re.findall(r"(gilt\s+für\s+[^.]+|adressat(?:en)?\s*[:]?\s*[^.]+|zuständig\s+ist\s+[^.]+)", s, flags=re.IGNORECASE)
        if adr:
            out["adressaten"] = [a.strip() for a in adr[:3]]
        # Gebiet
        geb = re.findall(r"(im\s+bundesgebiet|in\s+der\s+bundesrepublik\s+deutschland|landesweit|bundesweit)", s, flags=re.IGNORECASE)
        if geb:
            out["gebiet"] = list(dict.fromkeys([g.strip() for g in geb]))
        # Zeitlich / Fristen
        zeit = re.findall(r"(bis\s+zum\s+\d{1,2}\.\s*\d{1,2}\.\s*\d{4}|ab\s+dem\s+\d{1,2}\.\s*\d{1,2}\.\s*\d{4}|frist\s+von\s+[^.]+)", s, flags=re.IGNORECASE)
        if zeit:
            out["zeitlich"] = [z.strip() for z in zeit[:3]]
        # Sachlich (einfacher Proxy)
        sach = re.findall(r"(gilt\s+für\s+[^.]+|bereich\s*[:]?\s*[^.]+)", s, flags=re.IGNORECASE)
        if sach:
            out.setdefault("sachlich", [])[0:0] = [x.strip() for x in sach[:3]]
    except Exception:
        pass
    return out


def build_term_glossary(text: str) -> Dict[str, Any]:
    """Extract definitional sentences to build a minimal glossary."""
    s = (text or "")
    gloss: Dict[str, Any] = {"terms": []}
    try:
        import re
        patt = re.compile(r"([A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+)\s+(?:im\s+Sinne\s+dieses\s+Gesetzes|ist|sind)\s+[^.]{10,200}\.")
        for m in patt.finditer(s):
            gloss["terms"].append(m.group(0).strip())
    except Exception:
        pass
    return gloss


def tag_cross_references(text: str) -> Dict[str, Any]:
    """Classify references as static vs. dynamic by common formulations."""
    s = (text or "")
    refs = []
    try:
        import re
        for m in re.finditer(r"(in\s+der\s+Fassung\s+vom\s+\d{1,2}\.\s*\d{1,2}\.\s*\d{2,4})", s, flags=re.IGNORECASE):
            refs.append({"type": "static", "text": m.group(0)})
        for m in re.finditer(r"(in\s+der\s+jeweils\s+geltenden\s+Fassung)", s, flags=re.IGNORECASE):
            refs.append({"type": "dynamic", "text": m.group(0), "justified": False})
    except Exception:
        pass
    return {"refs": refs}


def detect_basic_rights_and_citation(text: str) -> Dict[str, Any]:
    """Detect basic rights mentions and a naive Art. 19 citation compliance hint."""
    s = (text or "")
    out = {"grundrechte": [], "art19_compliance": None}
    try:
        import re
        gr = re.findall(r"Art\.?\s*\d+[a-zA-Z]*\s*GG", s)
        if gr:
            out["grundrechte"] = list(dict.fromkeys([g.strip() for g in gr]))
        # Zitiergebot heuristic: phrase "Dieses Gesetz ... Art. X GG"
        if re.search(r"Dieses\s+Gesetz[^.]{0,80}Art\.?\s*\d+[a-zA-Z]*\s*GG", s, flags=re.IGNORECASE):
            out["art19_compliance"] = True
    except Exception:
        pass
    return out


def extract_transition_rules(text: str) -> Dict[str, Any]:
    """Extract presence of transition and retroactivity signals."""
    s = (text or "")
    present = False
    retro = False
    try:
        import re
        if re.search(r"Inkrafttreten|Übergangsregel|Übergangsvorschrift", s, flags=re.IGNORECASE):
            present = True
        if re.search(r"rückwirkend|Rückwirkung|gilt\s+ab\s+dem\s+früheren\s+Zeitpunkt", s, flags=re.IGNORECASE):
            retro = True
    except Exception:
        pass
    return {"present": present, "retroactivity": retro}


def extract_external_refs(text: str) -> List[Dict[str, Any]]:
    """Extract external references (DIN/ISO/AVV) and classify as normative/informative by cue words."""
    s = (text or "")
    out: List[Dict[str, Any]] = []
    try:
        import re
        for m in re.finditer(r"\b(DIN\s*\d+|ISO\s*\d+|AVV\s*[A-Z0-9\-]+)\b", s):
            token = m.group(1)
            # Heuristic binding
            normative = bool(re.search(r"muss|verbindlich|ist\s+einzuhalten", s[m.start():m.start()+200], flags=re.IGNORECASE))
            out.append({"token": token, "binding": ("normativ" if normative else "informativ")})
    except Exception:
        pass
    return out


def compute_clarity_metrics(text: str) -> Dict[str, Any]:
    """Compute clarity score (0..1) and vagueness density from simple proxies."""
    s = (text or "")
    try:
        import re
        if not s.strip():
            return {"clarity_score": 0.7, "vagueness_density": 0.0, "avg_sentence_len": 0.0}
        vague_terms = ["geeignet", "erforderlich", "angemessen", "zweckmäßig", "in der regel", "grundsätzlich"]
        words = re.findall(r"[A-Za-zÄÖÜäöüß\-]+", s)
        v_count = sum(1 for w in words if w.lower() in vague_terms)
        vagueness_density = v_count / max(1, len(words))
        # sentence length
        sentences = re.split(r"[.!?]", s)
        avg_len = sum(len(re.findall(r"\w+", sen)) for sen in sentences if sen.strip()) / max(1, len([sen for sen in sentences if sen.strip()]))
        # clarity inversely relates to vagueness and long sentences (simple affine mapping)
        clarity = max(0.0, min(1.0, 1.0 - (vagueness_density * 4.0) - (max(0.0, (avg_len - 20)) / 80.0)))
        return {"clarity_score": clarity, "vagueness_density": vagueness_density, "avg_sentence_len": avg_len}
    except Exception:
        return {"clarity_score": 0.6, "vagueness_density": 0.0, "avg_sentence_len": 0.0}


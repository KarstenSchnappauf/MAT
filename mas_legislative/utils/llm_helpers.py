from __future__ import annotations

"""
Lightweight GPT-5 helpers used as tie-breakers in ambiguous cases.

Design goals:
- Strictly optional: if LLM not available, helpers return None or passthrough.
- Budget-gated: very small, bounded usage; log clearly in CLI.
- Structured outputs with simple dicts; downstream re-validates deterministically.
"""

from typing import Any, Dict, List, Optional

import json

try:
    from langchain_openai import ChatOpenAI  # type: ignore
except Exception:
    ChatOpenAI = None  # type: ignore

try:
    from mas_legislative.config import OPENAI_API_KEY
    from mas_legislative.utils.logger import logger
    from mas_legislative.utils.audit import record_llm_token_usage
except Exception:  # pragma: no cover - fallback stubs
    OPENAI_API_KEY = ""
    class _Stub:
        def log_agent_start(self, *a, **k):
            pass
        def log_agent_output(self, *a, **k):
            pass
        def log_error(self, *a, **k):
            pass
    logger = _Stub()  # type: ignore
    def record_llm_token_usage(prompt, response):  # type: ignore
        return None


# Simple in-process limiter for LLM helper calls
_LLM_CALLS_MADE: Dict[str, int] = {}
_LLM_CALLS_LIMIT: Dict[str, int] = {
    "parse_anchor": 6,
    "intent_tiebreak": 6,
    "pick_canonical": 6,
    "pairwise_rerank": 4,
    "authority_intent": 6,
    "query_enrich": 6,
    "structured_citations": 6,
    "sentence_locator": 6,
    "canonical_contains": 6,
    "report_clarity": 3,
    "report_consolidate": 3,
}


def _llm_available() -> bool:
    return ChatOpenAI is not None and bool(OPENAI_API_KEY)


def _can_call(kind: str) -> bool:
    cur = int(_LLM_CALLS_MADE.get(kind, 0))
    lim = int(_LLM_CALLS_LIMIT.get(kind, 0))
    return cur < lim


def _mark_call(kind: str) -> None:
    _LLM_CALLS_MADE[kind] = int(_LLM_CALLS_MADE.get(kind, 0)) + 1


def _gpt5() -> Optional[Any]:  # returns ChatOpenAI | None
    try:
        if not _llm_available():
            return None
        # Reasoning models accept only default sampling; set explicit temperature=1
        return ChatOpenAI(model="gpt-5", temperature=1, openai_api_key=OPENAI_API_KEY)
    except Exception:
        return None


def parse_anchor_llm(anchor: str) -> Optional[Dict[str, Any]]:
    """Parse ambiguous statutory anchor into structured fields using GPT-5.

    Returns: {"normalized": str, "law_type": "§|Art.", "paragraph": str?, "absatz": str?, "satz": str?, "confidence": float}
    or None on failure/unavailability.
    """
    kind = "parse_anchor"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"anchor": anchor[:80]})
        prompt = (
            "Du bist ein Parser für deutsche Gesetzeszitate.\n"
            "Gib ein JSON mit Schlüsseln: law_type ('§' oder 'Art.'), paragraph, absatz, satz, normalized, confidence (0..1).\n"
            "Beispiele: '§24(2)s2' -> {law_type:'§', paragraph:'24', absatz:'2', satz:'2', normalized:'§ 24 Abs. 2 Satz 2'};\n"
            "'§44s' -> {law_type:'§', paragraph:'44', normalized:'§ 44', satz:null}.\n"
            f"ZITAT: {anchor}"
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        text = (getattr(resp, "content", None) or "").strip()
        data = json.loads(text) if text and text.startswith("{") else {}
        if not isinstance(data, dict):
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "normalized": data.get("normalized", "")})
        return data
    except Exception as e:  # pragma: no cover
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def intent_tiebreak_llm(topic: str, context: str = "") -> Optional[Dict[str, Any]]:
    """Disambiguate intent for topic searches.
    Returns: {"intent": "trivial_anchor|doctrine_research|case_law_pinpoint|malformed", "confidence": float}
    """
    kind = "intent_tiebreak"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"topic": topic[:80]})
        prompt = (
            "Klassifiziere die Suchabsicht knapp. Erlaube nur: trivial_anchor, doctrine_research, case_law_pinpoint, malformed.\n"
            f"TOPIC: {topic}\nCONTEXT: {context[:160]}\n"
            "Antworte als JSON {intent, confidence}."
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        text = (getattr(resp, "content", None) or "").strip()
        data = json.loads(text) if text and text.startswith("{") else {}
        if not isinstance(data, dict):
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "intent": data.get("intent", "")})
        return data
    except Exception as e:  # pragma: no cover
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def pick_canonical_llm(options: List[str], anchor: str = "", context: str = "") -> Optional[str]:
    """Pick most plausible canonical URL among options for the anchor/context."""
    kind = "pick_canonical"
    if not _can_call(kind) or not options:
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"count": len(options)})
        prompt = (
            "Wähle die plausibelste kanonische Quelle für das gegebene Zitat.\n"
            "ANTWORT nur als JSON {url, reason, confidence}.\n"
            f"ANCHOR: {anchor}\nKONTEXT: {context[:200]}\nOPTIONEN: " + json.dumps(options, ensure_ascii=False)
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        text = (getattr(resp, "content", None) or "").strip()
        data = json.loads(text) if text and text.startswith("{") else {}
        url = data.get("url") if isinstance(data, dict) else None
        if not url:
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "chosen": url})
        return str(url)
    except Exception as e:  # pragma: no cover
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def pairwise_rerank_llm(query: str, candidates: List[Dict[str, Any]]) -> Optional[List[int]]:
    """Return a list of indices (permutation) for candidates re-ordered by GPT-5 preferences.

    candidates: [{"title":..., "snippet":..., "url":...}]
    Output: [idx0, idx1, ...] or None.
    """
    kind = "pairwise_rerank"
    if not _can_call(kind) or not candidates:
        return None
    llm = _gpt5()
    if llm is None:
        return None


def authority_intent_llm(topic: str, context: str = "") -> Optional[Dict[str, Any]]:
    """Decide if authoritative sources likely exist and search is worthwhile.

    Returns: {"should_search": bool, "confidence": float, "reason": str}
    """
    kind = "authority_intent"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"topic": topic[:100]})
        prompt = (
            "Bewerte knapp, ob es wahrscheinlich eine amtliche/autoritative Quelle (EUR-Lex/Curia/gesetze-im-internet/BVerfG) zum TOPIC gibt. "
            "Antworte als JSON {should_search: true|false, confidence: 0..1, reason: string}.\n"
            f"TOPIC: {topic}\nCONTEXT: {context[:180]}"
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        text = (getattr(resp, "content", None) or "").strip()
        data = json.loads(text) if text and text.startswith("{") else {}
        if not isinstance(data, dict):
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "should_search": bool(data.get("should_search", False))})
        return data
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def query_enrich_llm(query: str, law_hint: str = "", context: str = "") -> Optional[List[str]]:
    """Generate 1–2 enriched legal queries focusing on anchor+context with law hints."""
    kind = "query_enrich"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"query": query[:120], "law_hint": law_hint[:24]})
        prompt = (
            "Erzeuge 1-2 präzise juristische Suchanfragen (nur eine pro Zeile) mit Pinpoint-/Gesetzestoken. "
            "Nutze LAW_HINT, falls vorhanden. Keine Sätze, keine Erklärungen.\n"
            f"QUERY: {query}\nLAW_HINT: {law_hint}\nCONTEXT: {context[:200]}"
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        text = (getattr(resp, "content", None) or "").strip()
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        out = list(dict.fromkeys(lines))[:2]
        if not out:
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "num": len(out)})
        return out
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def make_structured_citations_llm(text: str) -> Optional[List[Dict[str, Any]]]:
    """Extract structured citations from text: statutory (§/Art./Abs./Satz) and case-law (ECLI,Rn.)."""
    kind = "structured_citations"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"len": len(text or "")})
        prompt = (
            "Extrahiere Zitate als JSON-Liste. Jedes Element: {type:'statute'|'case', 'pinpoint_text': str, "
            "'paragraph': str?, 'absatz': str?, 'satz': str?, 'ecli': str?, 'rn': str?}. Nur JSON ausgeben.\n"
            f"TEXT:\n{text[:2000]}"
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        content = (getattr(resp, "content", None) or "").strip()
        data = json.loads(content) if content.startswith("[") else []
        if not isinstance(data, list):
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "n": len(data)})
        return data
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def sentence_locator_llm(anchor: str, text: str) -> Optional[str]:
    """Pick the exact sentence/clause immediately following the anchor within the given text."""
    kind = "sentence_locator"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"anchor": anchor[:60]})
        prompt = (
            "Finde den exacten Satz/Teilsatz direkt NACH dem Anker. Antworte NUR mit dem Satz (<=220 Zeichen).\n"
            f"ANKER: {anchor}\nTEXT:\n{text[:2000]}"
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        out = (getattr(resp, "content", None) or "").strip()
        if not out:
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "len": len(out)})
        return out[:220]
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def validate_canonical_contains_anchor_llm(anchor: str, page_text: str) -> Optional[Dict[str, Any]]:
    """Validate that the canonical page content truly contains/addresses the anchor. Returns {valid: bool, confidence, reason}."""
    kind = "canonical_contains"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"anchor": anchor[:60]})
        prompt = (
            "Prüfe, ob der TEXT den Anker (Paragraph/Artikel/ECLI/Rn.) wirklich enthält/abdeckt. "
            "Antworte als JSON {valid: true|false, confidence: 0..1, reason: string}.\n"
            f"ANKER: {anchor}\nTEXT:\n{page_text[:2500]}"
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        text = (getattr(resp, "content", None) or "").strip()
        data = json.loads(text) if text and text.startswith("{") else {}
        if not isinstance(data, dict):
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "valid": bool(data.get("valid"))})
        return data
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def edit_clarity_llm(md_text: str) -> Optional[str]:
    """Final clarity pass on the report: smooth phrasing, keep claims/citations; do not add new facts."""
    kind = "report_clarity"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"len": len(md_text or "")})
        prompt = (
            "Verbessere Stil und Klarheit des Berichts, ohne Inhalte zu ändern oder neue Behauptungen hinzuzufügen. "
            "Erhalte Zitate (kursiv) und Canonical-Zeilen. Gib NUR den überarbeiteten Markdown zurück.\n\n" + md_text[:9000]
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        out = (getattr(resp, "content", None) or "").strip()
        if not out:
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True})
        return out
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None


def consolidate_near_duplicates_llm(md_text: str) -> Optional[str]:
    """Consolidate near-duplicate cards (same doctrine + similar citations) into one, preserving citations."""
    kind = "report_consolidate"
    if not _can_call(kind):
        return None
    llm = _gpt5()
    if llm is None:
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"len": len(md_text or "")})
        prompt = (
            "Fasse in diesem Markdown nahe Duplikate (gleiche Doktrin, ähnliche Zitate) zu einer Karte zusammen. "
            "Behalte alle Zitate/Canonicals, gib eine kurze Begründung für die Zusammenlegung. Nur konsolidierten Markdown zurückgeben.\n\n" + md_text[:9000]
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        try:
            record_llm_token_usage(prompt, resp)
        except Exception:
            pass
        out = (getattr(resp, "content", None) or "").strip()
        if not out:
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True})
        return out
    except Exception as e:
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None
    try:
        logger.log_agent_start("LLM_HELPER", kind, {"k": len(candidates), "query": query[:80]})
        brief = [{"title": c.get("title", "")[:80], "snippet": c.get("content", c.get("snippet", ""))[:200], "url": c.get("url", "")[:120]} for c in candidates[:6]]
        prompt = (
            "Reihe die Kandidaten nach juristischer Relevanz zum Query.\n"
            "Antworte als JSON {order: [indices...]}, 0-basierte Indizes.\n"
            f"QUERY: {query}\nKANDIDATEN: " + json.dumps(brief, ensure_ascii=False)
        )
        resp = llm.invoke(prompt)  # type: ignore[attr-defined]
        text = (getattr(resp, "content", None) or "").strip()
        data = json.loads(text) if text and text.startswith("{") else {}
        order = data.get("order") if isinstance(data, dict) else None
        if not isinstance(order, list):
            return None
        # sanitize indexes
        k = len(brief)
        order_clean = [int(i) for i in order if isinstance(i, int) and 0 <= int(i) < k]
        if not order_clean:
            return None
        _mark_call(kind)
        logger.log_agent_output("LLM_HELPER", kind, {"ok": True, "order": order_clean})
        return order_clean
    except Exception as e:  # pragma: no cover
        logger.log_error("LLM_HELPER", e, {"action": kind})
        return None



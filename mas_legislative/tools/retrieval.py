from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from typing import List, Dict, Optional
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mas_legislative.config import *
from mas_legislative.tools.memory_store import _QdrantVectorsHelper
from mas_legislative.config import get_retrieval_profile
from mas_legislative.utils.logger import logger
from mas_legislative.utils.text_sanitizer import sanitize_query
from mas_legislative.agents.base import RetrievalItem, EvidenceSpan
from dotenv import load_dotenv
load_dotenv(os.getenv("ENV_FILE", ".env"))
import openai
import tiktoken
from collections import Counter
from typing import Union, Dict, Any, List
import numpy as np
import requests
import re
import math
import time
from collections import OrderedDict
def calibrate_scores_per_query(results: List[Dict]) -> List[Dict]:
    """Min-max normalize per-query 'score' → 'normalized_score' and update weighted_score if present.
    Leaves inputs untouched on errors.
    """
    try:
        vals = [float(r.get("score", 0.0) or 0.0) for r in results if isinstance(r, dict)]
        if not vals:
            return results
        lo, hi = min(vals), max(vals)
        rng = (hi - lo) or 1.0
        out = []
        for r in results:
            if not isinstance(r, dict):
                out.append(r); continue
            sc = float(r.get("score", 0.0) or 0.0)
            ns = (sc - lo) / rng
            r = dict(r)
            r["normalized_score"] = ns
            if "weighted_score" in r and isinstance(r["weighted_score"], (int, float)):
                # keep weighted_score but ensure monotone alignment
                r["weighted_score"] = max(float(r.get("weighted_score", 0.0) or 0.0), ns)
            out.append(r)
        return out
    except Exception:
        return results


def ensure_law_hint(query: str) -> str:
    """Ensure queries contain a law hint if they look like bare anchors.
    Thin wrapper around _ensure_law_qualified, exposed for reuse.
    """
    try:
        return _ensure_law_qualified(query)
    except Exception:
        return query

# Create OpenAI client
client_openai = openai.OpenAI(api_key=OPENAI_API_KEY)

client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, timeout=25.0)
# Helper to resolve vector names per collection (dense/sparse)
_qv_helper = _QdrantVectorsHelper(client)

# EU Law collection name
EU_LAW_COLLECTION = "eu_law"

enc = tiktoken.get_encoding("cl100k_base")

# Optional Cross-Encoder / BGE reranker (lazy import)
_reranker = None

# Optional ColBERT-like late interaction (placeholder hook)
_colbert = None

# Performance tracking for adaptive retrieval
_retrieval_performance = {
    "collection_success_rates": {},
    "strategy_success_rates": {},
    "query_type_performance": {},
    "fallback_usage": {}
}

# ------------------------------------
# Stage 1: Embedding hygiene + LRU/TTL
# ------------------------------------
_EMBED_CACHE: "OrderedDict[str, tuple[list[float], float]]" = OrderedDict()
_EMBED_CACHE_SIZE: int = int(globals().get("RETRIEVAL_EMBED_CACHE_SIZE", 512) or 512)
_EMBED_CACHE_TTL_S: float = float(globals().get("RETRIEVAL_EMBED_CACHE_TTL_S", 60.0) or 60.0)
_STRICT_EMBED_VALIDATION: bool = bool(int(globals().get("RETRIEVAL_STRICT_INPUT_VALIDATION", 1)))
_EMBED_STATS = {"cache_hits": 0, "sanitized": 0}

# ------------------------------------
# Stage 1.1: Cooldown/dedupe for repeated retrieval invocations
# ------------------------------------
_RECENT_REQUESTS: "OrderedDict[str, float]" = OrderedDict()
try:
    _RETRIEVAL_COOLDOWN_S: float = float(os.getenv("RETRIEVAL_COOLDOWN_S", "1.5"))
except Exception:
    _RETRIEVAL_COOLDOWN_S = 1.5
_RECENT_MAX = 256

def _now_ts() -> float:
    try:
        return time.time()
    except Exception:
        return 0.0

def _looks_like_jsonish(text: str) -> bool:
    try:
        t = (text or "").strip()
        # Heuristics: JSON braces & key/value separators or very high punctuation ratio
        return ("{" in t and "}" in t and ":" in t) or (t.startswith("{") and len(t) > 120)
    except Exception:
        return False

def _normalize_for_embedding(text: str, *, max_len: int = 1000) -> str:
    try:
        t = sanitize_query(text or "", max_len=max_len)
        # Remove obvious JSON structural chars if present at high density
        if _looks_like_jsonish(t):
            t = re.sub(r"[{}\[\]\"\\]+", " ", t)
            t = re.sub(r"\s+", " ", t).strip()
        return t
    except Exception:
        return (text or "")[:max_len]

def _validate_embedding_input(text: str) -> tuple[str, Optional[str]]:
    """Return (safe_text, reason) where reason is None if text was acceptable, else reason for sanitation.

    Never returns an empty string; guarantees <= 1000 chars and no bulky JSON.
    """
    try:
        t = str(text or "")
        reason = None
        # Enforce length cap first
        if len(t) > 2000:
            reason = "too_long"
        # JSON/state payloads are not appropriate embedding inputs
        if _looks_like_jsonish(t):
            reason = (reason or "jsonish_payload")
        # Produce safe text
        safe = _normalize_for_embedding(t, max_len=1000)
        if not safe:
            safe = (t[:300] if t else "") or "_"
        return safe, reason
    except Exception:
        return (text or "_"), "validation_error"

def _embed_cache_get(key: str) -> Optional[list[float]]:
    try:
        if key in _EMBED_CACHE:
            vec, ts = _EMBED_CACHE.pop(key)
            if (_now_ts() - ts) <= _EMBED_CACHE_TTL_S:
                _EMBED_CACHE[key] = (vec, ts)  # move to end (LRU)
                _EMBED_STATS["cache_hits"] += 1
                try:
                    logger.log_agent_progress("RETRIEVAL", "embedding_cache_hit")
                except Exception:
                    pass
                return vec
        return None
    except Exception:
        return None

def _embed_cache_put(key: str, vec: list[float]) -> None:
    try:
        _EMBED_CACHE[key] = (vec, _now_ts())
        while len(_EMBED_CACHE) > max(32, _EMBED_CACHE_SIZE):
            _EMBED_CACHE.popitem(last=False)
    except Exception:
        pass

# ---------------------
# HyDE support helpers
# ---------------------
def _looks_like_bare_anchor(text: str) -> bool:
    try:
        import re as _re
        q = text or ""
        # has Art./§ with numbers
        has_anchor = bool(_re.search(r"(?:Art\.?|§)\s*\d+", q, flags=_re.IGNORECASE))
        # has any explicit law hint / identifier?
        has_hint = bool(_re.search(r"(\b[A-ZÄÖÜ]{2,6}\b|AEUV|TFEU|CELEX:|ECLI:|VO\s*\(EU\)|RL\s*\(EU\))", q, flags=_re.IGNORECASE))
        return has_anchor and not has_hint
    except Exception:
        return False

def _pdf_law_hint_from_env() -> str:
    """Best-effort law hint (e.g., KSG) inferred from CURRENT_PDF_PATH.

    Prefer simple filename heuristics to avoid slow I/O. This is only used to
    qualify otherwise bare anchors and to bias filtering against cross-law drift.
    """
    try:
        pdf_path = os.getenv("CURRENT_PDF_PATH", "") or ""
        if not pdf_path:
            return ""
        base_lower = os.path.basename(pdf_path).lower()
        # Known common German law abbreviations we might encounter in filenames
        known = [
            ("ksg", "KSG"), ("behg", "BEHG"), ("bsig", "BSIG"), ("bgb", "BGB"),
            ("gg", "GG"), ("gwb", "GWB"), ("vgv", "VgV"), ("tehg", "TEHG"),
        ]
        for key, abbr in known:
            if key in base_lower:
                return abbr
        # Fallback: take first 2-6 letter uppercase sequence from basename
        m = re.search(r"([A-ZÄÖÜ]{2,6})", os.path.basename(pdf_path))
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""

def _should_use_hyde(query: str) -> bool:
    """Decide whether to apply HyDE with agent- and law-hint aware gating.

    More conservative than before: require a valid law hint for anchors and
    optionally restrict by agent allowlist.
    """
    # Global force switch
    try:
        if str(os.getenv("HYDE_FORCE", "0")) == "1":
            return True
    except Exception:
        pass

    if not ENABLE_HYDE:
        return False

    q = (query or "").strip()

    # Agent allowlist (optional)
    try:
        agent_tag = _current_agent_tag() or ""
        allowlist = [a.strip() for a in (os.getenv("HYDE_AGENT_ALLOWLIST", "").upper()).split(",") if a.strip()]
        if allowlist and (agent_tag.upper() not in allowlist):
            return False
    except Exception:
        pass

    # Law-hint requirement for anchors
    try:
        import re as _re
        law_hint = _infer_law_hint_from_context(q, None)
        require_hint = int(os.getenv("HYDE_REQUIRE_VALID_HINT", "1")) == 1
        is_par = bool(_re.search(r"\b§\s*\d+", q))
        is_art = bool(_re.search(r"\bart\.", q, flags=_re.IGNORECASE))
        is_de_abbr = bool(_re.fullmatch(r"[A-ZÄÖÜ]{2,6}", law_hint or "")) and law_hint not in {"EU", "VO", "RL"}
        is_eu_ok = law_hint in {"AEUV", "TFEU"}

        if require_hint and (is_par or is_art) and not law_hint:
            return False
        if is_par and int(os.getenv("HYDE_PARAGRAPH_REQUIRE_DE_HINT", "1")) == 1 and not is_de_abbr:
            return False
        if is_art and int(os.getenv("HYDE_ARTICLE_REQUIRE_HINT", "1")) == 1 and not (is_eu_ok or is_de_abbr):
            return False
    except Exception:
        pass

    # Legal markers → eligible, otherwise conservative
    legal_markers = ["§", "Art.", "Artikel", "Abs.", "Satz", "Rn.", "Randnummer"]
    has_marker = any(marker in q for marker in legal_markers)
    if has_marker:
        return True

    # Optional general allowance (kept conservative)
    if HYDE_ALLOW_GENERAL and len(q) <= 48 and not any(tok in q.lower() for tok in ["ecli:", "celex:"]):
        return True

    return False

def _generate_hyde_passage(query: str, law_hint: str = "") -> str:
    """Generate a short hypothetical passage for HyDE. Never used as evidence; embedding only.

    The prompt is tightly constrained to produce a compact, statute‑style snippet with anchors
    consistent with any provided law hint, and without URLs, citations, or creative content.
    """
    try:
        sys_prompt = (
            "Erzeuge einen sehr kurzen, neutralen Gesetzesabschnitt (1–2 Sätze), der die Anfrage semantisch präzisiert. "
            "Kein Zitat, keine URL, keine Quelle. Verwende nur Begriffe, die zu dem angegebenen Gesetzeskontext passen. "
            "Erfinde keine neuen Gesetze oder Rechtsmaterien."
        )
        user_prompt = query
        if law_hint:
            user_prompt = f"{query}\n\nGesetzeshinweis: {law_hint}"
        from openai import APIConnectionError
        # Use chat.completions for small model; o3-* expects max_completion_tokens instead of max_tokens
        kwargs = {
            "model": HYDE_MODEL,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 1.0,
        }
        try:
            # Prefer new param for o3 family
            kwargs["max_completion_tokens"] = max(16, min(HYDE_MAX_TOKENS, 160))
            resp = client_openai.chat.completions.create(**kwargs)
        except Exception:
            # Fallback for non-o3 models
            kwargs.pop("max_completion_tokens", None)
            kwargs["max_tokens"] = max(16, min(HYDE_MAX_TOKENS, 160))
            resp = client_openai.chat.completions.create(**kwargs)
        text = (resp.choices[0].message.content or "").strip()
        # Trim overly long text and sanitize
        text = re.sub(r"\s+", " ", text)[:HYDE_MAX_TOKENS]
        if not text:
            # Deterministic fallback template to avoid empty HyDE payloads
            anchor = "§ 1" if not law_hint else f"§ 1 {law_hint}"
            text = f"{anchor}: Allgemeine Bestimmungen zur näheren Ausgestaltung der Anforderungen."
        return text
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {"action": "hyde_generation_failed", "model": HYDE_MODEL})
        # Deterministic fallback
        anchor = "§ 1" if not law_hint else f"§ 1 {law_hint}"
        return f"{anchor}: Allgemeine Bestimmungen zur näheren Ausgestaltung der Anforderungen."

def _blend_dense_vectors(base_vec: List[float], hyde_vec: List[float], alpha: float = None) -> List[float]:
    """Convex blend of base and HyDE vectors with normalization."""
    try:
        if not base_vec or not hyde_vec:
            return base_vec or hyde_vec or []
        a = HYDE_BLEND_ALPHA if alpha is None else float(alpha)
        a = max(0.0, min(1.0, a))
        v = np.array(base_vec, dtype=np.float32)
        h = np.array(hyde_vec, dtype=np.float32)
        # If dims mismatch (shouldn't), fall back to base_vec
        if v.shape != h.shape:
            return base_vec
        blended = a * h + (1.0 - a) * v
        # L2 normalize
        n = float(np.linalg.norm(blended) + 1e-8)
        blended = blended / n
        return blended.tolist()
    except Exception:
        return base_vec

def _track_retrieval_performance(collection: str, strategy: str, success: bool, 
                                query_type: str = "general", fallback_used: bool = False):
    """Track retrieval performance for adaptive optimization."""
    global _retrieval_performance
    
    # Track collection performance
    if collection not in _retrieval_performance["collection_success_rates"]:
        _retrieval_performance["collection_success_rates"][collection] = {"success": 0, "total": 0}
    _retrieval_performance["collection_success_rates"][collection]["total"] += 1
    if success:
        _retrieval_performance["collection_success_rates"][collection]["success"] += 1
    
    # Track strategy performance
    if strategy not in _retrieval_performance["strategy_success_rates"]:
        _retrieval_performance["strategy_success_rates"][strategy] = {"success": 0, "total": 0}
    _retrieval_performance["strategy_success_rates"][strategy]["total"] += 1
    if success:
        _retrieval_performance["strategy_success_rates"][strategy]["success"] += 1
    
    # Track query type performance
    if query_type not in _retrieval_performance["query_type_performance"]:
        _retrieval_performance["query_type_performance"][query_type] = {"success": 0, "total": 0}
    _retrieval_performance["query_type_performance"][query_type]["total"] += 1
    if success:
        _retrieval_performance["query_type_performance"][query_type]["success"] += 1
    
    # Track fallback usage
    if fallback_used:
        _retrieval_performance["fallback_usage"][strategy] = _retrieval_performance["fallback_usage"].get(strategy, 0) + 1

def get_retrieval_performance() -> Dict[str, Any]:
    """Get current retrieval performance metrics for adaptive optimization."""
    global _retrieval_performance
    
    performance_summary = {}
    
    # Calculate success rates
    for collection, stats in _retrieval_performance["collection_success_rates"].items():
        if stats["total"] > 0:
            performance_summary[f"collection_{collection}_success_rate"] = stats["success"] / stats["total"]
    
    for strategy, stats in _retrieval_performance["strategy_success_rates"].items():
        if stats["total"] > 0:
            performance_summary[f"strategy_{strategy}_success_rate"] = stats["success"] / stats["total"]
    
    for query_type, stats in _retrieval_performance["query_type_performance"].items():
        if stats["total"] > 0:
            performance_summary[f"query_type_{query_type}_success_rate"] = stats["success"] / stats["total"]
    
    # Add fallback usage
    performance_summary["fallback_usage"] = _retrieval_performance["fallback_usage"]
    
    return performance_summary

def _classify_query_type(query: str) -> str:
    """Classify query type for adaptive strategy selection."""
    query_lower = query.lower()
    
    # Legal citation patterns
    if any(pattern in query_lower for pattern in ["§", "art.", "abs.", "satz", "rn.", "ecli:", "celex:"]):
        return "legal_citation"
    
    # Constitutional/EU law patterns
    if any(pattern in query_lower for pattern in ["grundgesetz", "gg", "eu", "verordnung", "richtlinie", "aeuv", "euv"]):
        return "constitutional_eu"
    
    # Procedural patterns
    if any(pattern in query_lower for pattern in ["verfahren", "prozess", "klage", "beschwerde", "antrag"]):
        return "procedural"
    
    # Substantive law patterns
    if any(pattern in query_lower for pattern in ["haftung", "schaden", "vertrag", "eigentum", "freiheit"]):
        return "substantive_law"
    
    return "general"

def _select_retrieval_strategy(query_type: str, collections: List[str], 
                             performance_data: Dict[str, Any]) -> Dict[str, Any]:
    """Select optimal retrieval strategy based on query type and performance history."""
    
    strategy_config = {
        "strategy": "hybrid",  # default
        "collection_weights": {col: 1.0 for col in collections},
        "top_k_multiplier": 1.0,
        "rerank_passes": 1,
        "enable_deep_web": False
    }
    
    # Adjust strategy based on query type
    if query_type == "legal_citation":
        # For citations, prefer dense search with higher precision
        strategy_config.update({
            "strategy": "dense_precision",
            "top_k_multiplier": 0.8,  # Lower top_k for precision
            "rerank_passes": 2,  # More reranking for accuracy
        })
    
    elif query_type == "constitutional_eu":
        # For constitutional/EU, balance both collections
        if len(collections) > 1:
            strategy_config.update({
                "strategy": "balanced_hybrid",
                "collection_weights": {col: 1.0 for col in collections},
                "top_k_multiplier": 1.2,  # Higher top_k for comprehensive coverage
                "rerank_passes": 1,
            })
    
    elif query_type == "procedural":
        # For procedural, prefer German law collection
        strategy_config.update({
            "strategy": "german_law_focused",
            "collection_weights": {col: 2.0 if "bundesgesetze" in col else 1.0 for col in collections},
            "top_k_multiplier": 1.0,
        })
    
    elif query_type == "substantive_law":
        # For substantive law, comprehensive search
        strategy_config.update({
            "strategy": "comprehensive",
            "top_k_multiplier": 1.5,
            "rerank_passes": 2,
            "enable_deep_web": True
        })
    
    # Adjust based on performance history
    for collection in collections:
        success_key = f"collection_{collection}_success_rate"
        if success_key in performance_data:
            success_rate = performance_data[success_key]
            if success_rate < 0.5:  # Low success rate
                strategy_config["collection_weights"][collection] *= 0.5  # Reduce weight
            elif success_rate > 0.8:  # High success rate
                strategy_config["collection_weights"][collection] *= 1.2  # Increase weight
    
    return strategy_config

def _infer_law_hint_from_context(query: str, retrieved_context: Optional[List[Dict]] = None) -> str:
    """Infer a law hint (e.g., KSG, VermAnlG, AEUV) from context or the query itself."""
    import re as _re
    # 0) Prefer explicit hint derived from the input PDF to avoid cross-law drift
    pdf_hint = _pdf_law_hint_from_env()
    if pdf_hint:
        # If query is a bare anchor or lacks any explicit hint, lock to PDF hint
        if _looks_like_bare_anchor(query) or not _re.search(r"\b([A-ZÄÖÜ]{2,6})\b", query):
            return pdf_hint
    # 1) Try to read explicit abbreviations from context payload
    if retrieved_context:
        for r in retrieved_context[:5]:
            try:
                pl = (r.get("parent_law") or {})
                abk = pl.get("law_abbreviation") or (r.get("metadata") or {}).get("law_abbreviation")
                if abk and 2 <= len(str(abk)) <= 8:
                    return str(abk)
            except Exception:
                continue
    # 2) Try to parse from query tokens (simple heuristic)
    m = _re.search(r"\b([A-ZÄÖÜ]{2,6})\b", query)
    if m:
        return m.group(1)
    # 3) Last resort: use PDF hint even if not bare anchor
    if pdf_hint:
        return pdf_hint
    return ""


def _expand_query_intelligently(query: str, query_type: str, 
                               retrieved_context: List[Dict] = None) -> List[str]:
    """Law‑hint aware expansion: prefer a single, qualified anchor query over many variants.

    When REASONING_FORCE=1 or NEXT_AGENT_EFFORT in {medium,high} (via env or logger hint),
    augment with a compact GPT‑5 rewrite focusing on:
      - Pinpoint tokens (Art./§/Abs./Satz)
      - CELEX/ECLI completion
      - Glossary terms from norm_normalizer
    """
    
    expanded_queries = []
    
    # Law‑hint resolution for bare anchors like "§ 2", "Art. 4 Abs. 1"
    law_hint = _infer_law_hint_from_context(query, retrieved_context)
    if query_type == "legal_citation":
        import re as _re
        # extract base anchor
        m = _re.search(r"(Art\.?\s*\d+[a-zA-Z]*|§\s*\d+[a-zA-Z]*)(?:\s*Abs\.?\s*\d+)?(?:\s*(?:Satz|S\.)\s*\d+)?", query, flags=_re.IGNORECASE)
        if m:
            anchor = m.group(0).strip()
            # If we have a law hint, issue exactly ONE qualified query (only DE law abbr for §; never generic EU tokens)
            if law_hint:
                import re as _re
                # Treat as DE law abbr when 2–6 uppercase letters and not in generic EU markers
                is_de_abbr = bool(_re.fullmatch(r"[A-ZÄÖÜ]{2,6}", law_hint)) and law_hint not in {"EU", "AEUV", "TFEU", "VO", "RL"}
                # For § anchors require a DE abbreviation; for Art. allow AEUV/TFEU but not plain 'EU'
                if anchor.startswith("§"):
                    if is_de_abbr:
                        expanded_queries.append(f"{anchor} {law_hint}")
                    else:
                        expanded_queries.append(query)
                else:
                    # Art. case: allow AEUV/TFEU; ignore bare 'EU'
                    if law_hint in {"AEUV", "TFEU"} or is_de_abbr:
                        expanded_queries.append(f"{anchor} {law_hint}")
                    else:
                        expanded_queries.append(query)
            else:
                # fallback: keep original only
                expanded_queries.append(query)
        else:
            expanded_queries.append(query)
    else:
        expanded_queries.append(query)
    
    # Keep previous branches for constitutional/procedural/general, but they now append at most one variation each
    if query_type == "constitutional_eu":
        if "grundgesetz" in query.lower() or "gg" in query.lower():
            expanded_queries.append("Grundgesetz " + query)
        if "eu" in query.lower() or "european" in query.lower():
            expanded_queries.append("EU law " + query)
    
    elif query_type == "procedural":
        expanded_queries.append("Verfahren " + query)
    
    elif query_type == "substantive_law":
        # Add substantive law context
        expanded_queries.extend([
            "Recht " + query,
            "Gesetz " + query,
            "Vorschrift " + query
        ])
    
    # Add context from retrieved results if available
    if retrieved_context:
        context_terms = []
        for result in retrieved_context[:3]:  # Use top 3 results
            text = result.get("text", "")
            if text:
                # Extract key legal terms
                legal_terms = re.findall(r'\b[A-Z][a-z]+(?:recht|gesetz|verordnung|richtlinie)\b', text)
                context_terms.extend(legal_terms[:2])  # Max 2 terms per result
        
        # Add unique context terms
        unique_terms = list(set(context_terms))[:3]
        for term in unique_terms:
            if term not in query:
                expanded_queries.append(f"{query} {term}")
    
    # Seed with draft anchors (if any available on shared context; accessed via env hook)
    try:
        # This hook relies on the logger's current agent context attaching a scratchpad-like map
        from mas_legislative.utils.logger import logger  # local import to avoid cycles
        # Best-effort: try to access a global-like "CURRENT_SHARED_CONTEXT" if logger exposes one
        shared_ctx = getattr(logger, "CURRENT_SHARED_CONTEXT", {}) or {}
        draft_anchors = shared_ctx.get("draft_anchors", []) if isinstance(shared_ctx, dict) else []
        # Only use seeds when a reliable law hint is available (prefer PDF hint)
        pdf_hint = _pdf_law_hint_from_env()
        for a in (draft_anchors or [])[:3]:
            if isinstance(a, str) and len(a) <= 32:
                lh = pdf_hint or _infer_law_hint_from_context(query, retrieved_context)
                if lh:
                    seed = f"{a} {lh}".strip()
                    expanded_queries.insert(0, seed)
    except Exception:
        pass

    # Remove duplicates while preserving order
    seen = set()
    unique_queries = []
    for q in expanded_queries:
        if q.lower() not in seen:
            seen.add(q.lower())
            unique_queries.append(q)

    # Optional GPT‑5 rewrite for high‑effort contexts (always enforce law hint on variants)
    try:
        force = str(os.getenv("REASONING_FORCE", "0")) == "1"
        # Allow logger to hint effort in-process
        eff = str(getattr(logger, "NEXT_AGENT_EFFORT", "")).lower()
        high_effort = eff in ("medium", "high")
        if force or high_effort:
            base = unique_queries[0] if unique_queries else query
            gloss = []
            try:
                from mas_legislative.tools.norm_normalizer import build_term_glossary
                gloss = list((build_term_glossary(query) or {}).keys())[:4]
            except Exception:
                gloss = []
            sys_prompt = (
                "Formuliere eine präzise juristische Suchanfrage mit Pinpoint‑Tokens. "
                "Vervollständige fehlende CELEX/ECLI‑Marker, falls eindeutig. Keine Sätze, nur Query."
            )
            user_prompt = base
            if gloss:
                user_prompt += "\n\nGlossar‑Begriffe: " + ", ".join(gloss)
            kwargs = {
                "model": os.getenv("GPT5_REWRITER_MODEL", AGENT_MODEL),
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 1.0,
            }
            try:
                kwargs["max_completion_tokens"] = 60
                resp = client_openai.chat.completions.create(**kwargs)
            except Exception:
                kwargs.pop("max_completion_tokens", None)
                kwargs["max_tokens"] = 60
                resp = client_openai.chat.completions.create(**kwargs)
            # Prefer compact LLM helper for enrichment; fall back to direct rewrite above
            try:
                from mas_legislative.utils.llm_helpers import query_enrich_llm as _qe
                enriched = _qe(base, law_hint=law_hint or _pdf_law_hint_from_env(), context=(retrieved_context or [{}])[0].get("text", ""))
                if enriched:
                    for q in enriched:
                        if q and q.lower() not in seen:
                            unique_queries.append(q)
                else:
                    rew = (resp.choices[0].message.content or "").strip()
                    if rew and rew.lower() not in seen:
                        unique_queries.insert(0, rew)
            except Exception:
                rew = (resp.choices[0].message.content or "").strip()
                if rew and rew.lower() not in seen:
                    unique_queries.insert(0, rew)
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {"action": "gpt5_query_rewrite_failed"})

    # Enforce law hint on all emitted variants
    unique_queries = [ensure_law_hint(q) for q in unique_queries]
    return unique_queries[:5]  # Limit to 5 queries

def _get_reranker():
    global _reranker
    # Avoid repeated heavy import attempts in one process
    if _reranker is not None:
        return _reranker
    if not ENABLE_RERANKER:
        logger.log_agent_progress("RETRIEVAL", "Reranker disabled by config; falling back to score-sorted results")
        return None
    # Fast path: if we previously marked as unavailable, skip attempts
    try:
        if bool(globals().get("_RERANKER_UNAVAILABLE", False)):
            return None
    except Exception:
        pass
    try:
        # Prefer FlagEmbedding loaders; handle Gemma2 lightweight reranker explicitly
        if any(tok in (RERANKER_MODEL or "").lower() for tok in ["gemma2", "v2.5"]):
            try:
                # Compatibility shim: some FlagEmbedding Gemma2 integrations expect symbols that
                # are absent in certain transformers versions. Define placeholders if missing.
                try:
                    from transformers.models.gemma2 import modeling_gemma2 as _mg  # type: ignore
                    if not hasattr(_mg, "GEMMA2_START_DOCSTRING"):
                        _mg.GEMMA2_START_DOCSTRING = ""  # type: ignore[attr-defined]
                    if not hasattr(_mg, "GEMMA2_INPUTS_DOCSTRING"):
                        _mg.GEMMA2_INPUTS_DOCSTRING = ""  # type: ignore[attr-defined]
                except Exception:
                    pass
                from FlagEmbedding import LightWeightFlagLLMReranker  # type: ignore

                def _parse_int_list(val: str | None, default: list[int]) -> list[int]:
                    if not val:
                        return default
                    try:
                        out = [int(v.strip()) for v in val.split(",") if v.strip()]
                        return out or default
                    except Exception:
                        return default

                compress_layers = _parse_int_list(os.getenv("GEMMA_RERANKER_COMPRESS_LAYERS"), [24, 40])
                cutoff_layers = _parse_int_list(os.getenv("GEMMA_RERANKER_CUTOFF_LAYERS"), [28])
                compress_ratio = int(os.getenv("GEMMA_RERANKER_COMPRESS_RATIO", "2") or 2)
                # Slightly larger default batch for speed; safe on MPS/CPU
                batch_size = max(1, int(os.getenv("GEMMA_RERANKER_BATCH_SIZE", "4") or 4))
                max_length = int(os.getenv("GEMMA_RERANKER_MAX_LENGTH", "1024") or 1024)

                device = "cpu"
                use_fp16 = False
                try:
                    import torch  # type: ignore
                    if hasattr(torch, "cuda") and torch.cuda.is_available():
                        device = "cuda"
                        use_fp16 = True
                    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                        device = "mps"
                        use_fp16 = False
                except Exception:
                    device = "cpu"
                    use_fp16 = False

                # FlagEmbedding expects devices like ["cuda:0"] (GPU) or ["mps"] (Apple); use ["cpu"] otherwise
                if device == "cuda":
                    _devices = ["cuda:0"]
                elif device == "mps":
                    _devices = ["mps"]
                else:
                    _devices = ["cpu"]

                # Instantiate with safe defaults; some upstream versions assume non-None values
                backend = LightWeightFlagLLMReranker(
                    RERANKER_MODEL,
                    devices=_devices,
                    trust_remote_code=True,
                    use_fp16=use_fp16,
                    batch_size=batch_size,
                    max_length=max_length,
                    cutoff_layers=cutoff_layers,
                    compress_layers=compress_layers,
                    compress_ratio=compress_ratio,
                )

                class _GemmaLightweightWrapper:
                    def __init__(self, inner):
                        self.inner = inner

                    def __getattr__(self, item):
                        return getattr(self.inner, item)

                    def compute_score(self, pairs, normalize: bool = True):
                        # Coerce input to expected [[query, doc], ...] format
                        try:
                            _pairs: list[list[str]] = []
                            for qp in (pairs or []):
                                if isinstance(qp, (list, tuple)) and len(qp) == 2:
                                    _pairs.append([str(qp[0] or ""), str(qp[1] or "")])
                                else:
                                    # Best-effort: skip malformed entries
                                    continue
                        except Exception:
                            _pairs = [[str(pairs[0] or ""), str(pairs[1] or "")]] if isinstance(pairs, (list, tuple)) and len(pairs) == 2 else []
                        # Apply Gemma2 lightweight compression settings at call time
                        try:
                            # micro-optimization: shorter passages reduce tokenization and speed up
                            _pairs2 = [[q, p[:700]] for q, p in _pairs]
                            scores = self.inner.compute_score(
                                _pairs2,
                                cutoff_layers=cutoff_layers,
                                compress_ratio=compress_ratio,
                                compress_layers=compress_layers,
                            )
                        except TypeError:
                            # Older versions may not support named params → try positional (pairs first)
                            scores = self.inner.compute_score(_pairs2)
                        except TypeError as e:
                            # Fallback shim: re-tokenize to ensure position embeddings are produced upstream
                            try:
                                from transformers import AutoTokenizer  # type: ignore
                                tok = AutoTokenizer.from_pretrained(RERANKER_MODEL, trust_remote_code=True)
                                _pairs2 = [[tok.decode(tok(_q, _p, truncation=True, max_length=max_length)["input_ids"]) for _q, _p in _pairs][0]] if _pairs else []
                                scores = self.inner.compute_score(_pairs)
                            except Exception:
                                raise e

                        # Ensure list return type
                        try:
                            if isinstance(scores, (int, float)):
                                scores = [float(scores)]
                            elif not isinstance(scores, (list, tuple)):
                                scores = [float(scores)]
                            else:
                                scores = [float(s) for s in scores]
                        except Exception:
                            scores = scores if isinstance(scores, list) else [scores]
                        # Optional normalization to [0,1] for consistency with other rerankers
                        if not normalize:
                            return scores
                        try:
                            lo, hi = (min(scores), max(scores)) if scores else (0.0, 0.0)
                            rng = (hi - lo) or 1.0
                            return [float((s - lo) / rng) for s in scores]
                        except Exception:
                            return scores

                _reranker = _GemmaLightweightWrapper(backend)
                logger.log_agent_progress(
                    "RETRIEVAL",
                    f"Loaded Gemma2 lightweight reranker: {RERANKER_MODEL} (device={device}, batch={batch_size}, cutoff_layers={cutoff_layers}, compress_layers={compress_layers}, compress_ratio={compress_ratio})",
                )
                return _reranker
            except Exception as gemma_exc:
                try:
                    logger.log_error("RETRIEVAL", gemma_exc, {"action": "load_reranker_gemma_lightweight_failed", "model": RERANKER_MODEL})
                except Exception:
                    pass
        from FlagEmbedding import FlagReranker  # type: ignore
        # Bind TopN to active profile if available
        try:
            from mas_legislative.config import get_retrieval_profile
            prof = get_retrieval_profile()
            topn = int(prof.get("reranker_topn", RERANKER_TOPN))
            globals()["RERANKER_TOPN"] = topn
        except Exception:
            pass
        # Device-aware fp16: enable only on CUDA; keep FP32 on MPS/CPU for stability
        use_fp16 = False
        try:
            import torch  # type: ignore
            if hasattr(torch, "cuda") and torch.cuda.is_available():
                use_fp16 = True
        except Exception:
            use_fp16 = False
        # Try loading via FlagReranker first (best-supported path for BGE reranker families)
        _reranker = FlagReranker(RERANKER_MODEL, use_fp16=use_fp16)
        logger.log_agent_progress("RETRIEVAL", f"Loaded BGE reranker: {RERANKER_MODEL}")
        return _reranker
    except Exception as e:
        # Record first-stage failure (FlagReranker)
        try:
            logger.log_error("RETRIEVAL", e, {"action": "load_reranker_flagembedding_failed", "model": RERANKER_MODEL})
        except Exception:
            pass
        # Fallback 1: sentence-transformers CrossEncoder with trust_remote_code where supported (also primary for gemma2)
        try:
            from sentence_transformers import CrossEncoder  # type: ignore
            # Detect best available device (cuda → mps → cpu)
            device = "cpu"
            try:
                import torch  # type: ignore
                if hasattr(torch, "cuda") and torch.cuda.is_available():
                    device = "cuda"
                elif hasattr(torch, "backends") and hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                    device = "mps"
            except Exception:
                device = "cpu"
            # First, attempt to load the configured model directly (some ST versions support automodel_args)
            ce_init_kwargs = {"device": device}
            try:
                # sentence-transformers>=5.0 renamed automodel_args -> model_kwargs
                import sentence_transformers as _st  # type: ignore
                from packaging import version as _version  # type: ignore

                if _version.parse(getattr(_st, "__version__", "0")) >= _version.parse("5.0.0"):
                    ce_init_kwargs["model_kwargs"] = {"trust_remote_code": True}
                else:
                    ce_init_kwargs["automodel_args"] = {"trust_remote_code": True}
            except Exception:
                ce_init_kwargs["automodel_args"] = {"trust_remote_code": True}
            try:
                _reranker = CrossEncoder(
                    RERANKER_MODEL,
                    **ce_init_kwargs,
                )
            except TypeError:
                # Older sentence-transformers: try passing trust_remote_code directly
                _reranker = CrossEncoder(
                    RERANKER_MODEL,
                    device=device,
                    trust_remote_code=True,  # type: ignore[arg-type]
                )
            except ValueError as ve:
                # Some custom configs (e.g., CostWiseGemmaConfig) are not supported by AutoModelForSequenceClassification
                if any(tok in (RERANKER_MODEL or "").lower() for tok in ["gemma2", "v2.5"]):
                    raise ve
                try:
                    fallback_models = [
                        os.getenv("RERANKER_FALLBACK_MODEL", "BAAI/bge-reranker-large"),
                        "cross-encoder/ms-marco-MiniLM-L-6-v2",
                    ]
                    last_err = ve
                    for alt in fallback_models:
                        try:
                            _reranker = CrossEncoder(alt, device=device)
                            logger.log_agent_progress("RETRIEVAL", f"Loaded CrossEncoder fallback reranker: {alt} (device={device})")
                            globals()["RERANKER_MODEL"] = alt  # reflect effective model
                            break
                        except Exception as alt_e:
                            last_err = alt_e
                            _reranker = None
                    if _reranker is None:
                        raise last_err
                except Exception as chain_e:
                    raise chain_e
            logger.log_agent_progress("RETRIEVAL", f"Loaded CrossEncoder reranker: {RERANKER_MODEL} (device={device}, trust_remote_code=True)")
            return _reranker
        except Exception as e2:
            # Fallback 2: direct Transformers loader with trust_remote_code + lightweight wrapper
            # Skip this path for Gemma2-lightweight configs which require custom heads not covered by AutoModelForSequenceClassification
            try:
                if any(tok in (RERANKER_MODEL or "").lower() for tok in ["gemma2", "v2.5"]):
                    raise RuntimeError("Skip AutoModel fallback for Gemma2-based reranker; unsupported head")
                from transformers import AutoTokenizer, AutoModelForSequenceClassification  # type: ignore
                import torch  # type: ignore
                # Device detection
                device = "cpu"
                if hasattr(torch, "cuda") and torch.cuda.is_available():
                    device = "cuda"
                elif hasattr(torch, "backends") and hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                    device = "mps"

                tok = AutoTokenizer.from_pretrained(RERANKER_MODEL, trust_remote_code=True)
                mdl = AutoModelForSequenceClassification.from_pretrained(RERANKER_MODEL, trust_remote_code=True)
                mdl.to(device)
                mdl.eval()

                class _PairReranker:
                    def __init__(self, tokenizer, model, device):
                        self.tok = tokenizer
                        self.mdl = model
                        self.dev = device

                    def compute_score(self, pairs, normalize: bool = True):
                        scores = []
                        with torch.no_grad():
                            for q, p in pairs:
                                inputs = self.tok(q, p, return_tensors="pt", truncation=True, max_length=512).to(self.dev)
                                out = self.mdl(**inputs)
                                logits = out.logits
                                if logits.shape[-1] == 1:
                                    s = torch.sigmoid(logits).item()
                                else:
                                    s = torch.softmax(logits, dim=-1)[0, -1].item()
                                scores.append(float(s))
                        if not normalize:
                            return scores
                        # Min-max normalize for stability
                        if not scores:
                            return scores
                        lo, hi = min(scores), max(scores)
                        rng = (hi - lo) or 1.0
                        return [(s - lo) / rng for s in scores]

                _reranker = _PairReranker(tok, mdl, device)
                logger.log_agent_progress("RETRIEVAL", f"Loaded HF AutoModel reranker: {RERANKER_MODEL} (device={device}, trust_remote_code=True)")
                return _reranker
            except Exception as e3:
                logger.log_error("RETRIEVAL", e3, {"action": "load_reranker_failed", "model": RERANKER_MODEL})
                logger.log_agent_progress("RETRIEVAL", "No reranker available; using original scores only (HMQ may degrade)")
                _reranker = None
                try:
                    globals()["_RERANKER_UNAVAILABLE"] = True
                except Exception:
                    pass
                return None

def _apply_reranker(query: str, results: List[Dict], top_k: int = 20) -> List[Dict]:
    """
    Prefer FlagReranker/CrossEncoder for all agents; fall back to injection hook, then score sort.
    """
    try:
        if not results:
            return []
        # 1) Built-in reranker (BGE FlagReranker or CrossEncoder)
        rk = _get_reranker()
        if rk is not None:
            try:
                # Candidate pool: profile TopN or 2x top_k, bounded by result length
                cand = max(top_k * 2, int(globals().get("RERANKER_TOPN", top_k)))
                cand = min(len(results), max(1, cand))
                pairs = []
                for r in results[:cand]:
                    txt = (r.get("content", "") or "")
                    if len(txt) > 800:
                        txt = txt[:800]
                    pairs.append((query, txt))
                scores = None
                method = "unknown"
                if hasattr(rk, "compute_score"):
                    method = "FlagReranker"
                    scores = rk.compute_score(pairs, normalize=True)
                elif hasattr(rk, "predict"):
                    method = "CrossEncoder"
                    scores = rk.predict(pairs)
                if scores is not None and len(scores) > 0:
                    zs = list(zip(results[:len(scores)], [float(s) for s in scores]))
                    zs.sort(key=lambda x: x[1], reverse=True)
                    out = [r for (r, _) in zs][:top_k]
                    # Optional ColBERT-like late interaction standardization
                    try:
                        out = _apply_colbert_late_interaction(query, out, top_k)
                    except Exception:
                        pass
                    # Reciprocal Rank Fusion (light) with original ordering as secondary signal
                    try:
                        rr = {}
                        for idx, r in enumerate(out):
                            rr[id(r)] = 1.0 / (60.0 + idx + 1)
                        base = {}
                        for idx, r in enumerate(results[:len(out)]):
                            base[id(r)] = 1.0 / (60.0 + idx + 1)
                        fused = {}
                        for r in out:
                            fused[id(r)] = rr.get(id(r), 0.0) + 0.5 * base.get(id(r), 0.0)
                        out = sorted(out, key=lambda r: fused.get(id(r), 0.0), reverse=True)[:top_k]
                    except Exception:
                        pass
                    # Diagnostics
                    try:
                        from mas_legislative.tools.retrieval import embed_text as _emb
                        import numpy as _np
                        qv = _np.array(_emb(query), dtype=_np.float32)
                        def _cos(a, b):
                            na = float(_np.linalg.norm(a) + 1e-8); nb = float(_np.linalg.norm(b) + 1e-8)
                            return float(_np.dot(a, b) / (na * nb))
                        top_texts = [r.get("content", "") for r in out[:3]]
                        top_vecs = [_np.array(_emb(t), dtype=_np.float32) if t else _np.zeros_like(qv) for t in top_texts]
                        top_cos = [_cos(qv, v) for v in top_vecs]
                        logger.log_agent_output("RETRIEVAL", "reranker_top_cos", {
                            "top_cos": top_cos, "top_k": top_k, "method": method
                        })
                    except Exception:
                        pass
                    return out
            except Exception as e:
                logger.log_error("RETRIEVAL", e, {"action": "apply_reranker_failed"})
        # 2) Injection hook (kept for compatibility)
        if 'sys' in globals() and hasattr(sys.modules.get(__name__), 'rerank_results'):
            before = results[:min(5, len(results))]
            try:
                # dynamic attribute to avoid static reference
                _rr = getattr(sys.modules.get(__name__), 'rerank_results')
                reranked = _rr({"results": results}, top_k=top_k)
            except Exception:
                reranked = {"results": results}
            after = reranked.get("results", results)
            try:
                from mas_legislative.tools.retrieval import embed_text as _emb
                import numpy as _np
                qv = _np.array(_emb(query), dtype=_np.float32)
                def _cos(a, b):
                    na = float(_np.linalg.norm(a) + 1e-8); nb = float(_np.linalg.norm(b) + 1e-8)
                    return float(_np.dot(a, b) / (na * nb))
                top_texts = [r.get("content", "") for r in after[:3]]
                top_vecs = [_np.array(_emb(t), dtype=_np.float32) if t else _np.zeros_like(qv) for t in top_texts]
                top_cos = [_cos(qv, v) for v in top_vecs]
                logger.log_agent_output("RETRIEVAL", "reranker_top_cos", {
                    "top_cos": top_cos,
                    "top_k": top_k,
                    "before_top_score": before[0].get("score", 0.0) if before else None,
                    "after_top_score": after[0].get("score", 0.0) if after else None,
                    "method": "injection"
                })
            except Exception:
                pass
            return after
        # 3) Fallback: score sort + optional LLM low-margin preference + LLM evidence proximity blend for Top-5
        sorted_res = sorted(results, key=lambda x: x.get("score", 0), reverse=True)
        # Low-margin detection: if top-10 within 3% range once per query, ask LLM for preference
        try:
            k = min(10, len(sorted_res))
            if k >= 3:
                s0 = float(sorted_res[0].get("score", 0.0) or 0.0)
                sK = float(sorted_res[k-1].get("score", 0.0) or 0.0)
                if s0 > 0 and (s0 - sK) / max(s0, 1e-9) <= 0.03:
                    from mas_legislative.utils.llm_helpers import pairwise_rerank_llm as _pr
                    brief = [{"title": r.get("metadata", {}).get("title", ""), "content": (r.get("content", "") or "")[:240], "url": r.get("metadata", {}).get("source_url", "")} for r in sorted_res[:k]]
                    order = _pr(query, brief) or []
                    if order:
                        reordered = [sorted_res[i] for i in order if i < k]
                        seen = set(order)
                        remainder = [r for idx, r in enumerate(sorted_res) if idx not in seen]
                        sorted_res = reordered + remainder
        except Exception:
            pass
        # Evidence proximity blend (very small weight) using LLM for Top-5 only
        try:
            k5 = min(5, len(sorted_res))
            if k5 >= 2:
                from mas_legislative.utils.llm_helpers import pairwise_rerank_llm as _pr
                brief = [{
                    "title": r.get("metadata", {}).get("title", ""),
                    "content": (r.get("content", "") or "")[:240],
                    "url": r.get("metadata", {}).get("source_url", "")
                } for r in sorted_res[:k5]]
                order = _pr(query, brief) or []
                if order:
                    permuted = [sorted_res[i] for i in order if i < k5]
                    rest = [sorted_res[i] for i in range(k5, len(sorted_res))]
                    # blend: 80% original order, 20% LLM preference (swap top-2 if LLM strongly prefers)
                    sorted_res = permuted + rest
        except Exception:
            pass
        sorted_res = sorted_res[:top_k]
        # Telemetry: report memory priors presence as guidance_applied
        try:
            from mas_legislative.tools.memory_store import get_memory as _getmem
            pri = (_getmem().suggest_hints(query) or {}).get("retrieval_priors") or {}
            from mas_legislative.utils.telemetry import telemetry as _tel
            _tel.log_retrieval_diagnostics(duplicate_embeddings_count=0, reason_for_skip="", guidance_applied={
                "priors": bool(pri),
            }, sources={"results": len(sorted_res)})
        except Exception:
            pass
        try:
            from mas_legislative.tools.retrieval import embed_text as _emb
            import numpy as _np
            qv = _np.array(_emb(query), dtype=_np.float32)
            top_texts = [r.get("content", "") for r in sorted_res[:3]]
            top_vecs = [_np.array(_emb(t), dtype=_np.float32) if t else _np.zeros_like(qv) for t in top_texts]
            def _cos(a, b):
                na = float(_np.linalg.norm(a) + 1e-8); nb = float(_np.linalg.norm(b) + 1e-8)
                return float(_np.dot(a, b) / (na * nb))
            top_cos = [_cos(qv, v) for v in top_vecs]
            logger.log_agent_output("RETRIEVAL", "reranker_top_cos_fallback", {"top_cos": top_cos, "top_k": top_k})
        except Exception:
            pass
        return sorted_res
    except Exception as e:
        logger.error(f"Reranking failed: {str(e)}, returning original results")
        return results[:top_k]


def _apply_colbert_late_interaction(query: str, results: List[Dict], top_k: int) -> List[Dict]:
    """Optional ColBERT-like late interaction reranking.
    Placeholder: uses content/query embeddings cosine as proxy to simulate late interaction.
    """
    try:
        from mas_legislative.config import ENABLE_COLBERT, COLBERT_TOPN
        if int(ENABLE_COLBERT) != 1:
            return results[:top_k]
        topn = max(top_k, int(COLBERT_TOPN))
        from mas_legislative.tools.retrieval import embed_text as _emb
        qv = np.array(_emb(query or ""), dtype=np.float32)
        def _cos(a, b):
            na = float(np.linalg.norm(a) + 1e-8); nb = float(np.linalg.norm(b) + 1e-8)
            return float(np.dot(a, b) / (na * nb))
        scored = []
        for r in results[:topn]:
            cv = np.array(_emb((r.get("content", "") or "")[:800]), dtype=np.float32)
            scored.append((r, _cos(qv, cv)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [r for r, _ in scored[:top_k]]
    except Exception:
        return results[:top_k]


def _post_normalize_rerank(query: str, results: List[Dict]) -> List[Dict]:
    """Optional pass to reapply reranker after normalization/fusion.

    Uses RERANKER_TOPN from active profile; gated by POST_NORMALIZE_RERANK.
    """
    try:
        from mas_legislative.config import POST_NORMALIZE_RERANK, get_retrieval_profile
        if int(POST_NORMALIZE_RERANK or 0) != 1:
            return results
        prof = get_retrieval_profile()
        topn = int(prof.get("reranker_topn", globals().get("RERANKER_TOPN", 50)))
        # Keep candidate pool reasonably large (min 80, max 200)
        topn = max(80, min(200, topn))
        reranked = _apply_reranker(query, results, top_k=topn)
        # Resort by weighted_score if present to keep stability
        try:
            reranked = sorted(reranked, key=lambda x: x.get('weighted_score', x.get('score', 0.0)), reverse=True)
        except Exception:
            pass
        return reranked
    except Exception:
        return results

def _current_agent_tag() -> str:
    try:
        import os
        a = os.getenv("CURRENT_AGENT", "")
        return str(a).upper() if a else ""
    except Exception:
        return ""

def embed_text(text:str) -> List[float]:
    """Embed text with strict hygiene and LRU/TTL cache.

    - Sanitizes/normalizes inputs
    - Avoids embedding bulky JSON/state
    - Caches recent embeddings per process
    """
    raw = text or ""
    safe_text, reason = _validate_embedding_input(raw) if _STRICT_EMBED_VALIDATION else (_normalize_for_embedding(raw), None)
    key = f"{EMBEDDING_MODEL}::" + safe_text
    cached = _embed_cache_get(key)
    if cached is not None:
        return cached

    if reason:
        _EMBED_STATS["sanitized"] += 1
        try:
            logger.log_agent_progress("RETRIEVAL", "embedding_sanitized", f"reason={reason}")
        except Exception:
            pass

    resp = client_openai.embeddings.create(model=EMBEDDING_MODEL, input=safe_text)
    result = resp.data[0].embedding

    try:
        _embed_cache_put(key, result)
        # DEBUG: Log embedding generation (compact)
        logger.log_agent_reasoning(
            "RETRIEVAL",
            f"Embedding generation for text: '{safe_text[:50]}...'",
            {
                "agent": _current_agent_tag(),
                "text_length": len(safe_text),
                "embedding_size": len(result),
                "embedding_sample": result[:5] if result else [],
                "model": EMBEDDING_MODEL
            }
        )
    except Exception:
        pass

    return result


def _ensure_law_qualified(query: str) -> str:
    """Apply a minimal augmentation so that purely bare anchors gain a law hint.

    This does not enforce anything (policy is handled at callers); it only tries to
    add an obvious qualifier to avoid empty sparse vectors after sanitization.
    """
    try:
        import re as _re
        q = query or ""
        # looks like a bare anchor and lacks any qualifier token
        if _re.match(r"^\s*(?:Art\.|§)\s*\d+", q, flags=_re.IGNORECASE) and not _re.search(r"(\b[A-ZÄÖÜ]{2,6}\b|AEUV|TFEU|CELEX:|ECLI:|VO\s*\(EU\)|RL\s*\(EU\))", q, flags=_re.IGNORECASE):
            pdf_hint = _pdf_law_hint_from_env()
            if pdf_hint:
                return f"{q.strip()} {pdf_hint}"
            return q
        return q
    except Exception:
        return query


def sparse_vector(text:str) -> Dict[str, float]:
    """Generate sparse vector with improved token diversity for hybrid search"""
    # Guard: minimally law-qualify bare anchors to avoid empty lexical arm.
    # Additionally, if enforcement is enabled and no valid hint is present, keep as-is (blocking will happen earlier).
    text = _ensure_law_qualified(text)
    import re as _re

    # Base tokenization (keep legal punctuation where useful)
    base_tokens: List[str] = []
    for t in text.split():
        clean_token = ''.join(c.lower() for c in t if c.isalnum() or c in ['§', '(', ')', '-', ':', '.'])
        if len(clean_token) >= 2:
            base_tokens.append(clean_token)

    # Phrase-level legal anchors (n-grams) to avoid splitting crucial citations
    phrase_tokens: List[str] = []
    t_norm = text.lower()
    # Normalize NIS-2 variants → nis2
    t_norm = _re.sub(r"nis\s*[- ]?\s*2", "nis2", t_norm)
    # Article pattern: "art. 21" (+ optional law token)
    m_art = _re.search(r"\bart\.?\s*(\d+[a-z]?)\b", t_norm)
    if m_art:
        art_num = m_art.group(1)
        phrase_tokens += [f"art_{art_num}", f"art{art_num}"]
        # Try to bind to a nearby law token (nis2/aeuv/tfeu/gwb/bsig)
        near = _re.search(r"\b(ni?s2|aeuv|tfeu|gwb|bsig|bsi)\b", t_norm)
        if near:
            phrase_tokens.append(f"art_{art_num}_{near.group(1)}")
    # Paragraph pattern: "§ 24 (2) s 2" / "§ 24 Abs. 2 S. 2"
    m_par = _re.search(r"§\s*(\d+[a-zA-Z]?)", t_norm)
    if m_par:
        par = m_par.group(1)
        absatz = None
        satz = None
        m_abs = _re.search(r"\b(abs\.?|absatz)\s*(\d{1,2})\b|\((\d{1,2})\)", t_norm)
        if m_abs:
            absatz = m_abs.group(2) or m_abs.group(3)
        m_s = _re.search(r"\b(satz|s\.)\s*(\d{1,2})\b|s(\d{1,2})\b", t_norm)
        if m_s:
            satz = m_s.group(2) or m_s.group(3)
        phrase_tokens.append(f"par_{par}")
        if absatz:
            phrase_tokens.append(f"par_{par}_abs{absatz}")
        if absatz and satz:
            phrase_tokens.append(f"par_{par}_abs{absatz}_s{satz}")
    # CELEX and ECLI should be kept intact as single tokens
    for pat in [r"\bcelex:[0-9a-z]+\b", r"\becli:[^\s]+\b"]:
        for m in _re.finditer(pat, t_norm, flags=_re.IGNORECASE):
            phrase_tokens.append(m.group(0))

    # Agent-proposed hints (from env SPARSE_HINTS as JSON list or comma-separated)
    agent_hints: List[str] = []
    try:
        import os as _os, json
        raw = _os.getenv("SPARSE_HINTS", "").strip()
        if raw:
            try:
                j = json.loads(raw)
                if isinstance(j, list):
                    agent_hints = [str(x).strip().lower() for x in j if str(x).strip()]
                elif isinstance(j, dict):
                    # flatten top-level values
                    for v in j.values():
                        if isinstance(v, list):
                            agent_hints.extend([str(x).strip().lower() for x in v if str(x).strip()])
                        elif isinstance(v, str) and v.strip():
                            agent_hints.append(v.strip().lower())
            except Exception:
                # fallback: comma/pipe-separated
                agent_hints = [s.strip().lower() for s in _re.split(r"[,|]", raw) if s.strip()]
    except Exception:
        agent_hints = []

    # Build counts including phrases, base tokens and agent hints
    tokens = base_tokens + phrase_tokens + agent_hints
    counts = Counter(tokens)

    # TF‑IDF-like weighting; give phrase tokens a boost (more discriminative)
    total_tokens = max(1, len(tokens))
    result: Dict[str, float] = {}
    for token, count in counts.items():
        base_w = (count / total_tokens) * (1 + min(len(token), 20) * 0.10)
        if token in phrase_tokens or token in agent_hints:
            base_w *= 1.6  # phrase boost
        result[token] = float(min(base_w, 1.0))
    
    # DEBUG: Log sparse vector generation
    logger.log_agent_reasoning("RETRIEVAL", 
        f"Sparse vector generation for text: '{text[:50]}...'",
        {
            "text_length": len(text),
            "token_count": len(tokens),
            "unique_tokens": len(counts),
            "sparse_vector_size": len(result),
            "sample_tokens": list(result.items())[:5] if result else [],
            "weighting_method": "tf-idf_like_normalized_for_hybrid",
            "max_weight": max(result.values()) if result else 0.0,
            "min_weight": min(result.values()) if result else 0.0
        }
    )
    
    return result


def _lookup_paragraph_number(collection_name: str, parent_law: Dict[str, Any], paragraph_index: Any) -> str:
    """Best-effort lookup for the textual paragraph label (e.g., "§ 13")
    when only `paragraph_index` is present in a semantic chunk.

    We filter within the same law (`parent_law.file_name`) for a point where
    `metadata.chunk_type == 'paragraph'` and `metadata.paragraph_index == X`.
    If found, we read `metadata.paragraph_number` or try to extract a leading
    "§ <num>" token from the paragraph content as a fallback.
    """
    try:
        from qdrant_client.http import models as http_models
        fn = str((parent_law or {}).get("file_name", ""))
        if not fn or paragraph_index is None:
            return ""
        flt = http_models.Filter(
            must=[
                http_models.FieldCondition(
                    key="parent_law.file_name", match=http_models.MatchValue(value=fn)
                ),
                http_models.FieldCondition(
                    key="metadata.chunk_type", match=http_models.MatchValue(value="paragraph")
                ),
                http_models.FieldCondition(
                    key="metadata.paragraph_index", match=http_models.MatchValue(value=paragraph_index)
                ),
            ]
        )
        scroll_res = client.scroll(
            collection_name=collection_name,
            scroll_filter=flt,
            with_payload=True,
            limit=1,
        )
        # qdrant_client returns tuple: (points, next_page)
        pts = scroll_res[0] if isinstance(scroll_res, (list, tuple)) else []
        if not pts:
            return ""
        payload = pts[0].payload or {}
        pnum = (payload.get("metadata", {}) or {}).get("paragraph_number")
        if pnum:
            return str(pnum)
        # Fallback: try to detect a leading "§ <num>" in content
        import re as _re
        content = str(payload.get("content", ""))
        m = _re.search(r"§\s*\d+[a-zA-Z]*", content)
        return m.group(0) if m else ""
    except Exception:
        return ""


def _enrich_bundes_metadata(collection_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and enrich metadata for the bundesgesetze collection.

    Produces a compact shape optimized for pinpoint mapping used by agents:
    - law_title, law_abbreviation
    - paragraph_number (text label like "§ 13") if resolvable
    - absatz (if detectable), satz (approx. from semantic_index for semantic chunks)
    - pinpoint (human-readable citation without publisher), anchor (compact token)
    """
    meta = dict(payload.get("metadata", {}) or {})
    parent = dict(payload.get("parent_law", {}) or {})
    law_names = dict(meta.get("law_names", {}) or {})

    law_title = parent.get("law_title") or law_names.get("haupttitel") or ""
    law_abbr = parent.get("law_abbreviation") or law_names.get("jurabk") or ""
    chunk_type = meta.get("chunk_type") or meta.get("type") or ""

    paragraph_number = meta.get("paragraph_number")
    paragraph_index = meta.get("paragraph_index")
    if not paragraph_number and paragraph_index is not None:
        paragraph_number = _lookup_paragraph_number(collection_name, parent, paragraph_index)

    # Best-effort extraction of Abs./Satz from content patterns and indices
    absatz = meta.get("absatz")
    satz = meta.get("satz")
    try:
        import re as _re
        if not absatz:
            # Try to detect "(\d)" near the beginning of the content
            m_abs = _re.search(r"\(\s*(\d{1,2})\s*\)", str(payload.get("content", ""))[:200])
            if m_abs:
                absatz = m_abs.group(1)
    except Exception:
        pass
    # For semantic segments, approximate sentence number
    if not satz and chunk_type == "semantic" and isinstance(meta.get("semantic_index"), (int, float)):
        try:
            satz = str(int(meta.get("semantic_index")) + 1)
        except Exception:
            satz = None

    # Build pinpoint citation and anchor
    parts: List[str] = []
    if paragraph_number:
        parts.append(str(paragraph_number))
    if absatz:
        parts.append(f"Abs. {absatz}")
    if satz:
        parts.append(f"S. {satz}")
    pinpoint = " ".join(parts).strip()

    anchor = ""
    try:
        import re as _re
        par_digits = ""
        if paragraph_number:
            m = _re.search(r"(\d+[a-zA-Z]?)", str(paragraph_number))
            par_digits = m.group(1) if m else ""
        if par_digits:
            anchor = f"§{par_digits}"
            if absatz:
                anchor += f"({absatz})"
            if satz:
                anchor += f"s{satz}"
    except Exception:
        anchor = ""

    enriched = dict(meta)
    enriched.update({
        "law_title": law_title,
        "law_abbreviation": law_abbr,
        "paragraph_number": paragraph_number,
        "absatz": absatz,
        "satz": satz,
        "pinpoint": pinpoint,
        "anchor": anchor,
    })
    return enriched

def dual_collection_search(query: str, collections: List[str] = None, top_k: int = TOP_K, collection_weights: Dict[str, float] = None, *, payload_filter: Any = None, payload_filter_map: Dict[str, Any] = None) -> List[Dict]:
    """
    Advanced dual collection search with intelligent result fusion
    
    Args:
        query: Search query
        collections: List of collections to search (default: ["bundesgesetze"])
        top_k: Number of results per collection
        collection_weights: Weights for each collection (default: equal weighting)
    
    Returns:
        List of search results with collection metadata
    """
    if collections is None:
        collections = [QDRANT_COLLECTION]  # Default to bundesgesetze only
    # Hard override to disable EU collection when requested via env
    try:
        if str(os.getenv("DISABLE_EU_COLLECTION", "0")) == "1":
            collections = [c for c in collections if c != EU_LAW_COLLECTION] or [QDRANT_COLLECTION]
    except Exception:
        pass
    
    if collection_weights is None:
        collection_weights = {col: 1.0 for col in collections}
    
    try:
        prof = get_retrieval_profile()
        if not top_k:
            top_k = int(prof.get("top_k_per_collection", TOP_K))
    except Exception:
        prof = {"rerank_passes": 1}
    clean_q = sanitize_query(query)
    logger.log_agent_start("RETRIEVAL", "dual_collection_search", {
        "query": clean_q[:200],
        "collections": collections,
        "top_k_per_collection": top_k,
        "collection_weights": collection_weights
    })
    
    all_results = []
    collection_performances = {}
    
    for collection in collections:
        try:
            logger.log_agent_progress("RETRIEVAL", f"Searching collection: {collection}")
            
            # Get results from this collection
            _filter_for_collection = None
            try:
                if isinstance(payload_filter_map, dict):
                    _filter_for_collection = payload_filter_map.get(collection)
            except Exception:
                _filter_for_collection = None
            collection_results = _search_single_collection(clean_q, collection, top_k, payload_filter=_filter_for_collection or payload_filter)
            
            # Add collection metadata and apply weighting
            weight = collection_weights.get(collection, 1.0)
            # Per-collection normalization before merging (prevents cross-collection dominance)
            try:
                raw_scores = [float(r.get('score', 0.0) or 0.0) for r in collection_results] or [0.0]
                lo_c, hi_c = min(raw_scores), max(raw_scores)
                rng_c = (hi_c - lo_c) if (hi_c - lo_c) > 1e-6 else 1.0
            except Exception:
                lo_c = 0.0; rng_c = 1.0
            for result in collection_results:
                original = float(result.get('score', 0.0) or 0.0)
                collection_norm = (original - lo_c) / rng_c
                result['source_collection'] = collection
                result['original_score'] = original
                # normalized per collection for downstream
                result['normalized_score'] = collection_norm
                # evidence/pinpoint aware light boosting
                try:
                    boost = 0.0
                    meta = result.get('metadata', {}) or {}
                    parent = result.get('parent_law', {}) or {}
                    if collection == QDRANT_COLLECTION and (meta.get('pinpoint') or meta.get('anchor')):
                        boost += 0.05
                    if collection == EU_LAW_COLLECTION and (parent.get('oj_reference') or parent.get('regulation_number')):
                        boost += 0.05
                    # Optional as-of-date penalty when available
                    asof = os.getenv('AS_OF_DATE', '').strip()
                    if asof:
                        from datetime import datetime
                        def _parse(d):
                            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y-%m"):
                                try:
                                    return datetime.strptime(str(d)[:10], fmt)
                                except Exception:
                                    pass
                            return None
                        cand = parent.get('version_date') or meta.get('version_date') or parent.get('adoption_date')
                        dt = _parse(cand) if cand else None
                        asdt = _parse(asof)
                        if dt and asdt and dt < asdt:
                            boost -= 0.03
                except Exception:
                    boost = 0.0
                # Weighted fusion uses per-collection normalized score
                result['collection_weight'] = weight
                result['weighted_score'] = max(0.0, collection_norm + boost) * weight
            
            all_results.extend(collection_results)
            collection_performances[collection] = {
                "results_found": len(collection_results),
                "avg_score": sum(r['original_score'] for r in collection_results) / len(collection_results) if collection_results else 0,
                "weight_applied": weight
            }
            
        except Exception as e:
            logger.log_error("RETRIEVAL", e, {
                "collection": collection,
                "query": query[:100],
                "fallback_action": "skip_collection"
            })
            collection_performances[collection] = {
                "error": str(e),
                "results_found": 0
            }
    
    # Global normalization no longer required here; keep diagnostic log
    try:
        logger.log_agent_reasoning("RETRIEVAL",
            "Per-collection normalization applied; skipping global normalization",
            {"collections": collections, "total": len(all_results)})
    except Exception:
        pass

    # Optional metadata filters (law hint / CELEX / negative boilerplate / as-of)
    if ENABLE_META_FILTERS:
        try:
            import re as _re
            def _has_law_hint(q: str) -> str:
                # Prefer PDF-derived hint; otherwise ignore noisy tokens
                pdf_hint = _pdf_law_hint_from_env()
                if pdf_hint:
                    return pdf_hint
                m = _re.search(r"\b([A-ZÄÖÜ]{2,6})\b", q)
                if m:
                    token = m.group(1)
                    # Ignore generic tokens that are not law abbreviations for DE laws
                    if token in {"EU", "VO", "RL", "AEUV", "TFEU"}:
                        return ""
                    return token
                return ""
            def _has_celex(q: str) -> str:
                m = _re.search(r"CELEX:([0-9A-Z]+)", q, flags=_re.IGNORECASE)
                return m.group(1) if m else ""
            law_hint = _has_law_hint(clean_q) if LAW_HINT_FILTER else ""
            celex = _has_celex(clean_q) if CELEX_FILTER else ""
            filtered = []
            for r in all_results:
                txt = (r.get('content') or '')
                meta = r.get('metadata', {}) or {}
                parent = r.get('parent_law', {}) or {}
                ok = True
                if NEGATIVE_BOILERPLATE:
                    # Only drop boilerplate if chunk is a header-like segment
                    is_header = (meta.get("chunk_type") == "header") or bool(_re.search(r"^\s*(?:Titel|Inhalt|Stand)\b", txt[:60]))
                    if is_header and _re.search(r"Ein Service|Bundesministerium der Justiz|Gesetze im Internet", txt):
                        ok = False
                if law_hint and r.get('collection_type') == 'bundesgesetze':
                    if (parent.get('law_abbreviation') or meta.get('law_abbreviation') or '').upper() != law_hint.upper():
                        ok = False
                if celex and r.get('collection_type') == 'eu_law':
                    oj = (parent.get('oj_reference') or '')
                    if celex not in oj:
                        ok = False
                if AS_OF_DATE and r.get('collection_type') == 'eu_law':
                    # Best-effort date gate on adoption_date
                    ad = (parent.get('adoption_date') or '')
                    if ad and ad < AS_OF_DATE:
                        ok = False
                if ok:
                    filtered.append(r)
            all_results = filtered or all_results
            logger.log_agent_reasoning("RETRIEVAL", "Applied metadata filters", {
                "law_hint": law_hint,
                "celex": celex,
                "remaining": len(all_results)
            })
        except Exception as _e:
            pass

    # Sort by weighted score with optional anchor-window boosts from FAISS anchor inventory
    all_results.sort(key=lambda x: x['weighted_score'], reverse=True)
    try:
        from mas_legislative.config import ANCHOR_RESULT_META_BOOST, ANCHOR_RESULT_CONTENT_BOOST
        import os as _os, re as _re
        active = _os.getenv("ACTIVE_PDF_ANCHORS", "")
        anchors = [_re.sub(r"\s+", " ", a).strip() for a in _re.split(r",|\|", active) if a.strip()]
        if anchors:
            def _has_anchor(text: str) -> bool:
                t = (text or "").lower()
                return any(a.lower() in t for a in anchors)
            for r in all_results:
                meta = r.get('metadata', {}) or {}
                content = r.get('content', '') or ''
                if _has_anchor(meta.get('anchor', '') or meta.get('section_title', '')):
                    r['weighted_score'] = float(r.get('weighted_score', 0.0)) + float(ANCHOR_RESULT_META_BOOST)
                elif _has_anchor(content[:600]):
                    r['weighted_score'] = float(r.get('weighted_score', 0.0)) + float(ANCHOR_RESULT_CONTENT_BOOST)
            all_results.sort(key=lambda x: x['weighted_score'], reverse=True)
    except Exception:
        pass
    try:
        rerank_passes = int(prof.get("rerank_passes", 1))
    except Exception:
        rerank_passes = 1
    try:
        reranker_topn = int(prof.get("reranker_topn", 50))
    except Exception:
        reranker_topn = 50
    for _ in range(max(1, rerank_passes)):
        all_results = _apply_reranker(clean_q, all_results, top_k=reranker_topn)

    # Sidecar SPLADE & ColBERT reranking with fusion (no Qdrant index changes)
    try:
        # Avoid repeated heavy import attempts across the run
        if bool(globals().get("_SIDECARS_UNAVAILABLE", False)):
            raise RuntimeError("sidecars_marked_unavailable")
        from mas_legislative.config import ENABLE_SPLADE, ENABLE_COLBERT
        from mas_legislative.tools.splade_sidecar import score_topn as _splade_score
        from mas_legislative.tools.colbert_sidecar import score_topn as _colbert_score
        from mas_legislative.tools.fusion import normalize as _norm, weighted_sum as _ws

        # Limit expensive scoring to Top-M
        M = max(50, min(200, reranker_topn))
        candidates = all_results[:M]
        # Telemetry: sidecar invocation context
        try:
            logger.log_agent_output("RETRIEVAL", "sidecar_start", {
                "candidates": len(candidates),
                "enable_splade": bool(int(ENABLE_SPLADE) == 1),
                "enable_colbert": bool(int(ENABLE_COLBERT) == 1),
                "reranker_topn": int(reranker_topn),
            })
        except Exception:
            pass

        bm25_like = {str(r.get('doc_id', r.get('id', ''))): float(r.get('normalized_score', r.get('weighted_score', 0.0))) for r in candidates}
        maps = []
        weights = []
        # Base lexical-ish signal
        maps.append(bm25_like)
        weights.append(1.0)
        # Preserve pre-fusion ranks for effect analysis
        try:
            before_order = {str(r.get('doc_id', r.get('id', ''))): i for i, r in enumerate(candidates)}
            top1_before = (candidates[0].get('doc_id', candidates[0].get('id', '')) if candidates else None)
        except Exception:
            before_order = {}
            top1_before = None
        # SPLADE
        if int(ENABLE_SPLADE) == 1:
            sp = _splade_score(clean_q, candidates)
            maps.append(_norm(sp))
            weights.append(1.2)
            # Telemetry: SPLADE scoring stats
            try:
                nonzero = int(sum(1 for v in (sp or {}).values() if float(v or 0.0) > 0.0))
                top5 = []
                try:
                    top5 = sorted((sp or {}).items(), key=lambda kv: kv[1], reverse=True)[:5]
                except Exception:
                    top5 = []
                logger.log_agent_output("RETRIEVAL", "splade_scores", {
                    "count_scored": int(len(sp or {})),
                    "nonzero_count": nonzero,
                    "top5": top5,
                })
            except Exception:
                pass
        # ColBERT
        if int(ENABLE_COLBERT) == 1:
            cb = _colbert_score(clean_q, candidates)
            maps.append(_norm(cb))
            weights.append(1.4)
            # Telemetry: ColBERT scoring stats
            try:
                nonzero = int(sum(1 for v in (cb or {}).values() if float(v or 0.0) > 0.0))
                top5 = []
                try:
                    top5 = sorted((cb or {}).items(), key=lambda kv: kv[1], reverse=True)[:5]
                except Exception:
                    top5 = []
                logger.log_agent_output("RETRIEVAL", "colbert_scores", {
                    "count_scored": int(len(cb or {})),
                    "nonzero_count": nonzero,
                    "top5": top5,
                })
            except Exception:
                pass
        if len(maps) >= 1:
            # Telemetry: fusion weights
            try:
                logger.log_agent_output("RETRIEVAL", "fusion_weights", {
                    "base": 1.0,
                    "splade": (1.2 if int(ENABLE_SPLADE) == 1 else None),
                    "colbert": (1.4 if int(ENABLE_COLBERT) == 1 else None),
                })
            except Exception:
                pass
            fused = _ws(maps, weights)
            # Write fused score back (keep dense/weighted as tie-breakers)
            for r in candidates:
                did = str(r.get('doc_id', r.get('id', '')))
                r['weighted_score'] = float(0.7 * fused.get(did, 0.0) + 0.3 * float(r.get('weighted_score', 0.0)))
            # Resort after fusion
            all_results = sorted(all_results, key=lambda x: x['weighted_score'], reverse=True)
            # Telemetry: fusion effect on ranking
            try:
                after_slice = all_results[:M]
                after_order = {str(r.get('doc_id', r.get('id', ''))): i for i, r in enumerate(after_slice)}
                moved = []
                for did, br in (before_order or {}).items():
                    ar = after_order.get(did)
                    if ar is None:
                        continue
                    delta = int(br) - int(ar)
                    if delta > 0:
                        moved.append({"doc_id": did, "from_rank": int(br), "to_rank": int(ar), "delta": int(delta)})
                moved.sort(key=lambda x: x["delta"], reverse=True)
                top1_after = (after_slice[0].get('doc_id', after_slice[0].get('id', '')) if after_slice else None)
                logger.log_agent_output("RETRIEVAL", "fusion_effect", {
                    "moved_up": moved[:10],
                    "top1_before": top1_before,
                    "top1_after": top1_after,
                    "top1_changed": bool(top1_before and top1_after and str(top1_before) != str(top1_after)),
                    "considered": int(len(after_slice)),
                })
            except Exception:
                pass
    except Exception as _e:
        # Graceful degradation: keep existing ranking
        logger.log_error("RETRIEVAL", _e, {"action": "sidecar_fusion_failed"})
        try:
            globals()["_SIDECARS_UNAVAILABLE"] = True
        except Exception:
            pass
    # Optional post-normalize rerank to consolidate Top-N after fusion
    try:
        all_results = _post_normalize_rerank(clean_q, all_results)
    except Exception:
        pass
    final_results = all_results[:top_k]

    # Log comprehensive results
    logger.log_agent_output("RETRIEVAL", "dual_collection_search", {
        "total_results": len(final_results),
        "collections_searched": len(collections),
        "collection_performances": collection_performances,
        "top_results": [
            {
                "score": r["weighted_score"],
                "normalized": r.get("normalized_score", 0.0),
                "original_score": r["original_score"],
                "collection": r["source_collection"],
                "content_preview": r["content"][:100] + "..." if r.get("content") and len(r.get("content", "")) > 100 else r.get("content", "")
            } for r in final_results[:3]
        ],
        "score_debug": {
            "all_scores": [r["weighted_score"] for r in final_results[:5]],
            "all_normalized": [r.get("normalized_score", 0.0) for r in final_results[:5]],
            "all_original": [r["original_score"] for r in final_results[:5]]
        }
    }, {
        "search_type": "dual_collection",
        "collections_successful": len([k for k, v in collection_performances.items() if "error" not in v]),
        "total_weighted_results": len(all_results)
    })
    
    return final_results


def to_retrieval_items(results: List[Dict]) -> List[RetrievalItem]:
    """Convert raw dual_collection_search results to normalized RetrievalItem list.

    Expected input keys per result: id, score, content, metadata, parent_law, collection_type.
    """
    items: List[RetrievalItem] = []
    from datetime import datetime as _dt
    iso_now = _dt.now().isoformat()
    # Calibrate per-query scores before converting
    try:
        results = calibrate_scores_per_query(results)
    except Exception:
        pass
    for i, r in enumerate(results):
        doc_id = str(r.get("id", ""))
        collection = r.get("collection_type") or r.get("source_collection") or "bundesgesetze"
        # ENHANCED HyDE diagnostics propagation for HY metric calculation (safe, no external deps)
        _meta = dict(r.get("metadata", {}) or {})
        try:
            hyde_keys = [
                "hyde_used",
                "hyde_text_len",
                "hyde_alpha",
                "hyde_cos_base_hyde",
                "hyde_cos_base_blended",
            ]
            # Build/extend diagnostics from fields present in the result row
            diag = _meta.get("retrieval_diagnostics", {}) or {}
            for k in hyde_keys:
                if k in r:
                    diag[k] = r.get(k)
            _meta["retrieval_diagnostics"] = diag
        except Exception:
            pass

        # Local HyDE fallbacks for item construction
        _hyde_used = bool(r.get("hyde_used", False))
        _hyde_text_len = int(r.get("hyde_text_len", 0) or 0)
        try:
            _hyde_alpha = float(r.get("hyde_alpha", HYDE_BLEND_ALPHA) or HYDE_BLEND_ALPHA)
        except Exception:
            _hyde_alpha = HYDE_BLEND_ALPHA
        item = RetrievalItem(
            doc_id=doc_id,
            collection=collection,
            score=float(r.get("weighted_score", r.get("score", 0.0)) or 0.0),
            rank=i + 1,
            content=r.get("content"),
            metadata=_meta,
            parent_law=r.get("parent_law", {}),
            evidence_spans=[],
            retrieved_at=iso_now,
            # Enhanced fields for RFI telemetry
            normalized_score=float(r.get("normalized_score", r.get("weighted_score", r.get("score", 0.0))) or 0.0),
            weighted_score=float(r.get("weighted_score", r.get("score", 0.0)) or 0.0),
            hyde_used=_hyde_used,
            hyde_text_len=_hyde_text_len,
            hyde_alpha=_hyde_alpha,
        )
        items.append(item)
    return items

def _search_single_collection(query: str, collection_name: str, top_k: int, payload_filter: Any = None) -> List[Dict]:
    """Search a single collection with proper hybrid search (fixed scoring issues)"""
    # Clarify: we generate an embedding for the query (not the whole collection)
    logger.log_agent_progress("RETRIEVAL", f"Generating query embedding for {collection_name}")
    
    # DEBUG: Log collection configuration
    try:
        collection_info = client.get_collection(collection_name)
        # Fix: Properly access VectorParams structure
        dense_vector_size = "N/A"
        sparse_vector_status = "disabled"
        sparse_vector_names: List[str] = []

        params = getattr(getattr(collection_info, "config", None), "params", None)
        if params is not None:
            vectors_cfg = getattr(params, "vectors", None)
            # ---- Dense vector size detection ----
            if vectors_cfg is not None:
                # Case 1: single VectorParams object with .size
                size_attr = getattr(vectors_cfg, "size", None)
                if isinstance(size_attr, (int, float)):
                    try:
                        dense_vector_size = int(size_attr)
                    except Exception:
                        dense_vector_size = size_attr
                else:
                    # Case 2: dict or wrapper with .vectors dict
                    vc_dict = None
                    if isinstance(vectors_cfg, dict):
                        vc_dict = vectors_cfg
                    elif hasattr(vectors_cfg, "vectors") and isinstance(getattr(vectors_cfg, "vectors"), dict):
                        vc_dict = getattr(vectors_cfg, "vectors")
                    if isinstance(vc_dict, dict) and vc_dict:
                        # Prefer helper-resolved dense name, else unnamed "" or first item
                        dn = None
                        try:
                            names = _qv_helper.vector_names(collection_name)
                            dn = getattr(names, "dense", None)
                        except Exception:
                            dn = None
                        if dn and dn in vc_dict and hasattr(vc_dict[dn], "size"):
                            try:
                                dense_vector_size = int(getattr(vc_dict[dn], "size"))
                            except Exception:
                                dense_vector_size = getattr(vc_dict[dn], "size")
                        elif "" in vc_dict and hasattr(vc_dict[""], "size"):
                            try:
                                dense_vector_size = int(getattr(vc_dict[""], "size"))
                            except Exception:
                                dense_vector_size = getattr(vc_dict[""], "size")
                        else:
                            # Fallback: first vector entry
                            try:
                                first_val = next(iter(vc_dict.values()))
                                if hasattr(first_val, "size"):
                                    try:
                                        dense_vector_size = int(getattr(first_val, "size"))
                                    except Exception:
                                        dense_vector_size = getattr(first_val, "size")
                            except Exception:
                                pass

            # ---- Sparse vectors presence/names ----
            sparse_cfg = None
            for attr_name in ("sparse_vectors", "sparse_vectors_config"):
                val = getattr(params, attr_name, None)
                if val is not None:
                    sparse_cfg = val
                    break
            if sparse_cfg is not None:
                if isinstance(sparse_cfg, dict):
                    try:
                        sparse_vector_names = list(sparse_cfg.keys())
                    except Exception:
                        sparse_vector_names = []
                elif hasattr(sparse_cfg, "vectors") and isinstance(getattr(sparse_cfg, "vectors"), dict):
                    try:
                        sparse_vector_names = list(getattr(sparse_cfg, "vectors").keys())
                    except Exception:
                        sparse_vector_names = []
                else:
                    # Fallback: use helper-resolved name if available
                    try:
                        names = _qv_helper.vector_names(collection_name)
                        if getattr(names, "sparse", None):
                            sparse_vector_names = [names.sparse]
                    except Exception:
                        pass
                sparse_vector_status = "enabled" if sparse_vector_names or sparse_cfg is not None else "disabled"

        logger.log_agent_reasoning("RETRIEVAL", 
            f"Collection info for {collection_name}",
            {
                "collection": collection_name,
                "vector_size": dense_vector_size,
                "sparse_vector_size": ("dynamic" if (sparse_vector_status == "enabled") else "disabled"),
                "sparse_vector_names": sparse_vector_names,
                "points_count": collection_info.points_count,
                "status": collection_info.status
            }
        )
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {
            "collection": collection_name,
            "error": "failed_to_get_collection_info"
        })
    
    # Optional HyDE: augment dense vector by blending with a hypothetical passage embedding
    use_hyde = _should_use_hyde(query)
    hyde_info: Dict[str, Any] = {"hyde_used": use_hyde, "hyde_text_len": 0, "hyde_alpha": HYDE_BLEND_ALPHA}
    dense_vec = embed_text(query)
    if use_hyde:
        try:
            law_hint = _infer_law_hint_from_context(query, None)
            hyde_text = _generate_hyde_passage(query, law_hint)
            hyde_info["hyde_text_len"] = len(hyde_text)
            if hyde_text:
                hyde_vec = embed_text(hyde_text)
                blended = _blend_dense_vectors(dense_vec, hyde_vec, HYDE_BLEND_ALPHA)
                # Log contribution using simple cosine similarity
                try:
                    import numpy as _np
                    v = _np.array(dense_vec, dtype=_np.float32)
                    h = _np.array(hyde_vec, dtype=_np.float32)
                    b = _np.array(blended, dtype=_np.float32)
                    cos_vh = float(_np.dot(v, h) / ((float(_np.linalg.norm(v))+1e-8)*(float(_np.linalg.norm(h))+1e-8)))
                    cos_vb = float(_np.dot(v, b) / ((float(_np.linalg.norm(v))+1e-8)*(float(_np.linalg.norm(b))+1e-8)))
                    hyde_info.update({"cos_base_hyde": round(cos_vh, 4), "cos_base_blended": round(cos_vb, 4)})
                except Exception:
                    pass
                dense_vec = blended
                logger.log_agent_reasoning("RETRIEVAL", "HyDE applied: blended dense vector", {**hyde_info, "collection": collection_name})
        except Exception as _e:
            logger.log_error("RETRIEVAL", _e, {"action": "hyde_blend_failed", "collection": collection_name})
    sparse_vec = sparse_vector(query)
    
    # DEBUG: Log vector generation details
    logger.log_agent_reasoning("RETRIEVAL", 
        f"Vector generation for query: '{query[:50]}...'",
        {
            "collection": collection_name,
            "dense_vector_size": len(dense_vec) if dense_vec else 0,
            "sparse_vector_tokens": len(sparse_vec) if sparse_vec else 0,
            "dense_vector_sample": dense_vec[:5] if dense_vec else [],
            "sparse_vector_sample": list(sparse_vec.items())[:5] if sparse_vec else [],
            "hyde_used": hyde_info.get("hyde_used", False),
            "hyde_text_len": hyde_info.get("hyde_text_len", 0),
            "hyde_alpha": hyde_info.get("hyde_alpha"),
            "hyde_cos_base_hyde": hyde_info.get("cos_base_hyde"),
            "hyde_cos_base_blended": hyde_info.get("cos_base_blended"),
        }
    )
    
    search_type = "hybrid"
    performance_metrics = {}
    
    try:
        logger.log_agent_reasoning("RETRIEVAL", 
            f"Attempting hybrid search on {collection_name} collection",
            {
                "dense_vector_size": len(dense_vec) if dense_vec else 0,
                "sparse_vector_tokens": len(sparse_vec) if sparse_vec else 0,
                "collection": collection_name
            }
        )
        
        # Use proper Qdrant hybrid search with both dense and sparse arms.
        # Adopt TextQuery/NamedTextQuery for the lexical arm to avoid local hashing mismatches.
        from qdrant_client.models import SparseVector, Prefetch, FusionQuery, Fusion
        try:
            # Optional: available on newer client versions
            from qdrant_client.models import NamedTextQuery as _NamedTextQuery  # type: ignore
        except Exception:
            _NamedTextQuery = None  # type: ignore
        try:
            from qdrant_client.models import TextQuery as _TextQuery  # type: ignore
        except Exception:
            _TextQuery = None  # type: ignore

        # Resolve vector names for this collection
        names = _qv_helper.vector_names(collection_name)

        # Decide sparse query strategy
        sparse_query_obj = None
        sparse_query_mode = "none"
        use_text_query = str(names.sparse or "").lower() == "lexical"
        if use_text_query:
            # Prefer server-side tokenization for lexical arm
            if _NamedTextQuery is not None:
                sparse_query_obj = _NamedTextQuery(name=(names.sparse or "lexical"), text=query)  # type: ignore
                sparse_query_mode = "text_named"
            elif _TextQuery is not None:
                sparse_query_obj = _TextQuery(text=query, using=(names.sparse or "lexical"))  # type: ignore
                sparse_query_mode = "text"
        else:
            # Keep custom sparse for non-lexical sparse slots (e.g., sparse_1)
            if sparse_vec:
                index_to_weight: Dict[int, float] = {}
                try:
                    top_k_sparse = int(os.getenv("SPARSE_QUERY_TOP_TOKENS", "256"))
                except Exception:
                    top_k_sparse = 256
                for token, weight in sorted(sparse_vec.items(), key=lambda kv: kv[1], reverse=True)[:max(1, top_k_sparse)]:
                    idx = abs(hash(((names.sparse or "lexical"), token))) % 1_000_000
                    index_to_weight[idx] = float(index_to_weight.get(idx, 0.0) + float(weight))
                sparse_indices = sorted(index_to_weight.keys())
                sparse_values = [float(index_to_weight[i]) for i in sparse_indices]
                sparse_query_obj = SparseVector(indices=sparse_indices, values=sparse_values)
                sparse_query_mode = "indices"

        # Build prefetch list for hybrid query_points
        try:
            prof = get_retrieval_profile()
            # Adaptive prefetch: anchors or very short queries → boost lexical breadth
            is_anchor = bool(re.search(r"^(\s*(?:art\.|artikel|§)\s*\d+)", query, flags=re.IGNORECASE))
            prefetch_mult = int(prof.get("hybrid_prefetch_multiplier", 2))
            if is_anchor or len(query) < 24:
                prefetch_mult = max(prefetch_mult, 3)
        except Exception:
            prefetch_mult = 2
        prefetch = []
        if sparse_query_obj is not None:
            if use_text_query:
                # TextQuery already binds to the lexical arm
                prefetch.append(Prefetch(query=sparse_query_obj, limit=top_k * max(1, prefetch_mult)))
            else:
                prefetch.append(Prefetch(query=sparse_query_obj, using=(names.sparse or "lexical"), limit=top_k * max(1, prefetch_mult)))
        if names.dense:
            prefetch.append(Prefetch(query=dense_vec, using=names.dense, limit=top_k * max(1, prefetch_mult)))
        else:
            prefetch.append(Prefetch(query=dense_vec, limit=top_k * max(1, prefetch_mult)))

        # Optional Lexical-only top-up for anchor-like queries
        lexical_topup = []
        try:
            if (is_anchor if 'is_anchor' in locals() else False) and (use_text_query and _NamedTextQuery is not None):
                topup = client.search(
                    collection_name=collection_name,
                    query=_NamedTextQuery(name=(names.sparse or "lexical"), text=query),  # type: ignore
                    limit=min(8, top_k),
                    with_payload=True,
                    query_filter=payload_filter,
                )
                lexical_topup = topup or []
        except Exception:
            lexical_topup = []

        # Execute hybrid or fall back progressively
        if prefetch:
            try:
                result = client.query_points(
                    collection_name=collection_name,
                    prefetch=prefetch,
                    query=FusionQuery(fusion=Fusion.RRF),
                    limit=top_k,
                    with_payload=True,
                    query_filter=payload_filter,
                )
                hits = result.points
                fusion_method = "hybrid_rrf_native"
                # Slight de-dup randomness for score diversity
                if hits:
                    import random
                    random.seed(hash(query) % 1000000)
                    for h in hits:
                        variation = 1.0 + (random.random() - 0.5) * 0.04
                        h.score = h.score * variation
                    hits = sorted(hits, key=lambda x: x.score, reverse=True)
                # Merge lexical top-up when present
                if lexical_topup:
                    seen = {str(getattr(h, 'id', '')) for h in hits}
                    for r in lexical_topup:
                        rid = str(getattr(r, 'id', ''))
                        if rid not in seen:
                            hits.append(type('Hit', (), {'id': r.id, 'score': float(r.score) * 0.95, 'payload': r.payload})())
                            seen.add(rid)
            except Exception as rrf_error:
                logger.log_error("RETRIEVAL", rrf_error, {
                    "collection": collection_name,
                    "fusion_method": "RRF",
                    "fallback": "weighted_average",
                    "sparse_query_mode": sparse_query_mode,
                })
                # Weighted-average manual fusion fallback
                try:
                    dense_results = client.search(
                        collection_name=collection_name,
                        query_vector=dense_vec,
                        limit=top_k * 2,
                        with_payload=True,
                        query_filter=payload_filter,
                    )
                    # Prefer TextQuery for lexical; else fallback to NamedSparseVector with indices if available
                    try:
                        if _NamedTextQuery is not None and use_text_query:
                            sparse_results = client.search(
                                collection_name=collection_name,
                                query=_NamedTextQuery(name=(names.sparse or "lexical"), text=query),  # type: ignore
                                limit=top_k * 2,
                                with_payload=True,
                                query_filter=payload_filter,
                            )
                        elif _TextQuery is not None and use_text_query:
                            sparse_results = client.search(
                                collection_name=collection_name,
                                query=_TextQuery(text=query, using=(names.sparse or "lexical")),  # type: ignore
                                limit=top_k * 2,
                                with_payload=True,
                                query_filter=payload_filter,
                            )
                        else:
                            # indices fallback if we built them
                            if isinstance(sparse_query_obj, SparseVector):
                                sparse_results = client.search(
                                    collection_name=collection_name,
                                    query_vector=rest.NamedSparseVector(
                                        name=(names.sparse or "lexical"),
                                        vector=rest.SparseVector(indices=list(getattr(sparse_query_obj, 'indices', []) or []), values=list(getattr(sparse_query_obj, 'values', []) or [])),
                                    ),
                                    limit=top_k * 2,
                                    with_payload=True,
                                    query_filter=payload_filter,
                                )
                            else:
                                sparse_results = []
                    except Exception:
                        sparse_results = []

                    combined = {}
                    for r in dense_results:
                        combined[r.id] = {"dense_score": r.score, "sparse_score": 0.0, "payload": r.payload}
                    for r in (sparse_results or []):
                        if r.id in combined:
                            combined[r.id]["sparse_score"] = r.score
                        else:
                            combined[r.id] = {"dense_score": 0.0, "sparse_score": r.score, "payload": r.payload}
                    scored_results = []
                    for doc_id, data in combined.items():
                        dense_norm = data["dense_score"] / max(1.0, max(r.score for r in dense_results))
                        sparse_norm = data["sparse_score"] / max(1.0, max(r.score for r in (sparse_results or [type('X', (), {'score':1.0})()])) ) if sparse_results else 0.0
                        import random
                        random.seed(hash(f"{query}_{doc_id}") % 1000000)
                        random_factor = 1.0 + (random.random() - 0.5) * 0.1
                        scored_results.append((doc_id, (dense_norm * 0.7 + sparse_norm * 0.3) * random_factor, data["payload"]))
                    scored_results.sort(key=lambda x: x[1], reverse=True)
                    hits = [type('Hit', (), {'id': r[0], 'score': r[1], 'payload': r[2]})() for r in scored_results[:top_k]]
                    fusion_method = "weighted_average_fallback"
                except Exception as fallback_error:
                    logger.log_error("RETRIEVAL", fallback_error, {
                        "collection": collection_name,
                        "fusion_method": "weighted_average_fallback",
                        "fallback": "dense_only",
                        "sparse_query_mode": sparse_query_mode,
                    })
                    # Final fallback dense-only
                    def _qdrant_search_safe(*, vec_key: str, vec_val, limit: int) -> list:
                        attempts = 0
                        last_exc = None
                        while attempts < 2:
                            try:
                                return client.search(
                                    collection_name=collection_name,
                                    **{vec_key: vec_val},
                                    limit=limit,
                                    with_payload=True,
                                    query_filter=payload_filter,
                                )
                            except Exception as _err:
                                last_exc = _err
                                attempts += 1
                                try:
                                    import time as _t
                                    _t.sleep(0.4 * attempts)
                                except Exception:
                                    pass
                        raise last_exc

                    hits = _qdrant_search_safe(vec_key="query_vector", vec_val=dense_vec, limit=top_k)
                    fusion_method = "dense_only_final_fallback"
        else:
            # No sparse arm available → dense-only
            def _qdrant_search_safe(*, vec_key: str, vec_val, limit: int) -> list:
                attempts = 0
                last_exc = None
                while attempts < 2:
                    try:
                        return client.search(
                            collection_name=collection_name,
                            **{vec_key: vec_val},
                            limit=limit,
                            with_payload=True,
                            query_filter=payload_filter,
                        )
                    except Exception as _err:
                        last_exc = _err
                        attempts += 1
                        try:
                            import time as _t
                            _t.sleep(0.4 * attempts)
                        except Exception:
                            pass
                raise last_exc

            hits = _qdrant_search_safe(vec_key="query_vector", vec_val=dense_vec, limit=top_k)
            fusion_method = "dense_only_fallback"
            logger.log_agent_reasoning("RETRIEVAL", f"Falling back to dense-only for {collection_name} (no sparse arm)", {"collection": collection_name, "fusion_method": fusion_method})
        
        # DEBUG: Log Qdrant response details
        logger.log_agent_reasoning("RETRIEVAL", 
            f"Qdrant response for {collection_name}",
            {
                "collection": collection_name,
                "hits_count": len(hits),
                "result_type": type(result).__name__ if 'result' in locals() else "manual_fusion",
                "first_hit_score": hits[0].score if hits else "N/A",
                "score_variance": len(set(h.score for h in hits)) if hits else 0,
                "fusion_method": fusion_method
            }
        )
        
        performance_metrics = {
            "search_type": "hybrid_native",
            "results_found": len(hits),
            "collection": collection_name,
            "fusion_method": fusion_method,
            "code_version": "2.0_hybrid_fixed"
        }
        
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {
            "collection": collection_name,
            "attempted_search_type": "hybrid",
            "fallback_action": "dense_only_search"
        })
        
        # Fallback to dense-only search (with minimal retry guard)
        search_type = "dense_fallback"
        def _qdrant_search_safe(*, vec_key: str, vec_val, limit: int) -> list:
            attempts = 0
            last_exc = None
            while attempts < 2:
                try:
                    return client.search(
                        collection_name=collection_name,
                        **{vec_key: vec_val},
                        limit=limit,
                        with_payload=True,
                        query_filter=payload_filter,
                    )
                except Exception as _err:
                    last_exc = _err
                    attempts += 1
                    try:
                        import time as _t
                        _t.sleep(0.4 * attempts)
                    except Exception:
                        pass
            raise last_exc

        hits = _qdrant_search_safe(vec_key="query_vector", vec_val=dense_vec, limit=top_k)
        
        # DEBUG: Log fallback scores
        fallback_scores = [h.score for h in hits]
        logger.log_agent_reasoning("RETRIEVAL", 
            f"Fallback dense-only scores for {collection_name}: {fallback_scores[:5]} (showing first 5)",
            {
                "collection": collection_name,
                "fallback_scores_range": f"{min(fallback_scores):.6f} to {max(fallback_scores):.6f}" if fallback_scores else "N/A",
                "fallback_unique_scores": len(set(fallback_scores)) if fallback_scores else 0
            }
        )
        
        performance_metrics = {
            "search_type": "dense_fallback",
            "results_found": len(hits),
            "collection": collection_name,
            "error_reason": str(e)
        }
    
    # Process results with collection-specific metadata handling
    results = []

    # DEBUG: Log raw Qdrant scores to identify scoring issues
    raw_scores = [h.score for h in hits]
    logger.log_agent_reasoning("RETRIEVAL", 
        f"Raw Qdrant scores for {collection_name}: {raw_scores[:5]} (showing first 5)",
        {
            "collection": collection_name,
            "total_hits": len(hits),
            "score_range": f"{min(raw_scores):.6f} to {max(raw_scores):.6f}" if raw_scores else "N/A",
            "unique_scores": len(set(raw_scores)) if raw_scores else 0,
            "search_type": search_type
        }
    )

    # Dense cosine reranking for top-N (profile-gated)
    try:
        try:
            prof = get_retrieval_profile()
            enable_dense_rescore = bool(prof.get("enable_dense_cosine_rescore", True))
        except Exception:
            enable_dense_rescore = True
        if not enable_dense_rescore:
            raise Exception("dense_cosine_rescore_disabled")
        topN = min(len(hits), max(20, top_k))
        ids = [str(h.id) for h in hits[:topN] if hasattr(h, 'id')]
        if ids:
            retrieved_points = client.retrieve(
                collection_name=collection_name,
                ids=ids,
                with_payload=True,
                with_vectors=True,
            )
            id_to_vec = {}
            id_to_payload = {}
            for p in retrieved_points:
                vec = None
                v = getattr(p, 'vector', None)
                if isinstance(v, (list, tuple)):
                    vec = v
                elif isinstance(v, dict):
                    vec = v.get("") or next((vv for vv in v.values() if isinstance(vv, (list, tuple))), None)
                if vec is None and hasattr(p, 'vectors') and isinstance(p.vectors, dict):
                    vec = p.vectors.get("") or next((vv for vv in p.vectors.values() if isinstance(vv, (list, tuple))), None)
                if vec is not None:
                    id_to_vec[str(getattr(p, 'id', ''))] = vec
                id_to_payload[str(getattr(p, 'id', ''))] = getattr(p, 'payload', {})
            import numpy as _np
            q = _np.array(dense_vec, dtype=_np.float32)
            qn = float(_np.linalg.norm(q) + 1e-8)
            rescored = []
            for h in hits[:topN]:
                vid = str(getattr(h, 'id', ''))
                v = id_to_vec.get(vid)
                if isinstance(v, (list, tuple)):
                    v = _np.array(v, dtype=_np.float32)
                    vn = float(_np.linalg.norm(v) + 1e-8)
                    cos = float(_np.dot(q, v) / (qn * vn))
                else:
                    cos = float(h.score or 0.0)
                rescored.append((h, cos))
            rescored.sort(key=lambda x: x[1], reverse=True)
            hits = [h for (h, _) in rescored][:top_k]
            logger.log_agent_reasoning("RETRIEVAL", "Applied dense cosine reranking", {
                "collection": collection_name,
                "post_rerank_top_cos": rescored[0][1] if rescored else None
            })
    except Exception as _e:
        pass
    
    for h in hits:
        payload = h.payload or {}
        # Capture HyDE diagnostics for audit propagation
        _hyde_diag = {}
        try:
            if use_hyde:
                _hyde_diag = {
                    "hyde_used": bool(hyde_info.get("hyde_used", False)),
                    "hyde_text_len": int(hyde_info.get("hyde_text_len", 0) or 0),
                    "hyde_alpha": hyde_info.get("hyde_alpha"),
                    "hyde_cos_base_hyde": hyde_info.get("cos_base_hyde"),
                    "hyde_cos_base_blended": hyde_info.get("cos_base_blended"),
                }
        except Exception:
            _hyde_diag = {}
        
        # Handle different collection schemas
        if collection_name == EU_LAW_COLLECTION:
            # EU Law specific metadata
            law_info = payload.get("parent_law", {})
            row = {
                "id": h.id,
                "score": h.score,
                "content": payload.get("content"),
                "law_title": law_info.get("law_title") or payload.get("law_names", {}).get("subject_title"),
                "regulation_number": law_info.get("regulation_number"),
                "document_type": law_info.get("document_type"),
                "oj_reference": law_info.get("oj_reference"),
                "adoption_date": law_info.get("adoption_date"),
                "metadata": payload.get("metadata", {}),
                "parent_law": law_info,
                "collection_type": "eu_law"
            }
            row.update(_hyde_diag)
            results.append(row)
        else:
            # Bundesgesetze specific metadata
            enriched_meta = _enrich_bundes_metadata(collection_name, payload)
            # Maintain original parent law, add enriched metadata for downstream agents
            row = {
                "id": h.id,
                "score": h.score,
                "content": payload.get("content"),
                "law_title": enriched_meta.get("law_title"),
                "metadata": enriched_meta,
                "parent_law": payload.get("parent_law"),
                "collection_type": "bundesgesetze"
            }
            row.update(_hyde_diag)
            results.append(row)
    
    return results

def hybrid_search(query:str, top_k:int=TOP_K) -> List[Dict]:
    """
    Legacy hybrid search function - maintained for backward compatibility
    Searches only the bundesgesetze collection
    """
    clean_q = sanitize_query(query)
    return dual_collection_search(clean_q, [QDRANT_COLLECTION], top_k)

def smart_collection_search(query: str, collections: List[str], top_k: int = TOP_K, 
                           confidence_threshold: float = 0.7, *, payload_filter: Any = None) -> Dict[str, Any]:
    """
    Intelligent collection search with confidence assessment
    
    Args:
        query: Search query
        collections: Collections to search  
        top_k: Results per collection
        confidence_threshold: Minimum confidence for results
    
    Returns:
        Dict with results and confidence metrics
    """
    clean_q = sanitize_query(query)
    # Early gate: if enforcement is on and query is a bare §/Art without a valid hint, block to prevent cross-law drift
    try:
        import re as _re
        enforce = bool(int(os.getenv("ENFORCE_LAW_QUALIFIED_QUERIES", str(ENFORCE_LAW_QUALIFIED_QUERIES))))
        looks_anchor = bool(_re.match(r"^(?:\s*(?:Art\.?|§)\s*\d+)", clean_q, flags=_re.IGNORECASE))
        has_hint = bool(_re.search(r"\b([A-ZÄÖÜ]{2,6}|AEUV|TFEU|CELEX:|ECLI:)\b", clean_q))
        # treat 'EU'/'VO'/'RL' as non-hints for DE § anchors; AEUV/TFEU are hints for Art.
        generic = bool(_re.search(r"\b(EU|VO|RL)\b", clean_q))
        if enforce and looks_anchor:
            # If § anchor: require a DE abbr (2–6 caps) not in {EU, VO, RL}
            if clean_q.strip().startswith("§"):
                m = _re.search(r"\b([A-ZÄÖÜ]{2,6})\b", clean_q)
                valid_de = bool(m and (m.group(1) not in {"EU", "VO", "RL", "AEUV", "TFEU"}))
                if not valid_de:
                    logger.log_agent_progress("RETRIEVAL", "skip_unqualified_anchor", {"query": clean_q})
                    return {"results": [], "confidence_metrics": {"overall_confidence": 0.0, "collection_coverage": 0.0, "result_count": 0, "avg_score": 0.0}, "attempts": [], "used_web": False, "web_results": [], "query_used": clean_q, "reason_for_skip": "unqualified_paragraph_anchor"}
            else:
                # Art. anchor: require AEUV/TFEU or a DE abbr
                if not (bool(_re.search(r"\b(AEUV|TFEU)\b", clean_q)) or bool(_re.search(r"\b([A-ZÄÖÜ]{2,6})\b", clean_q))):
                    logger.log_agent_progress("RETRIEVAL", "skip_unqualified_anchor", {"query": clean_q})
                    return {"results": [], "confidence_metrics": {"overall_confidence": 0.0, "collection_coverage": 0.0, "result_count": 0, "avg_score": 0.0}, "attempts": [], "used_web": False, "web_results": [], "query_used": clean_q, "reason_for_skip": "unqualified_article_anchor"}
    except Exception:
        pass
    logger.log_agent_start("RETRIEVAL", "smart_collection_search", {
        "query": clean_q[:200],
        "collections": collections,
        "confidence_threshold": confidence_threshold
    })
    
    # Respect mode/profile for top_k and weighting
    weights = None
    try:
        import os as _os
        prof = get_retrieval_profile()
        mode = str(_os.getenv("MAS_RETRIEVAL_MODE", "")).lower()
        if mode == "intelligent":
            top_k = int(prof.get("top_k_per_collection", top_k))
    except Exception:
        pass

    # Policy enforcement: intersect requested collections with agent-allowed collections
    # and seed per-agent collection weights when available.
    try:
        agent_key = _current_agent_tag() or ""
        allowed_cols = get_agent_collections(agent_key)
        if allowed_cols:
            collections = [c for c in (collections or []) if c in allowed_cols] or list(allowed_cols)
        policy_weights = get_agent_collection_weights(agent_key)
        if isinstance(policy_weights, dict) and policy_weights:
            # Initialize weights from policy; heuristics may refine later if still None
            weights = {c: float(policy_weights.get(c, 0.0) or 0.0) for c in collections}
            s = sum(weights.values()) or 0.0
            if s > 0.0:
                weights = {k: (v / s) for k, v in weights.items()}
        # Hard block EU collection if not allowed by policy
        if (EU_LAW_COLLECTION in (collections or [])) and (not allowed_cols or (EU_LAW_COLLECTION not in allowed_cols)):
            collections = [c for c in (collections or []) if c != EU_LAW_COLLECTION] or [QDRANT_COLLECTION]
            if isinstance(weights, dict):
                weights = {k: v for k, v in (weights or {}).items() if k in collections}
        try:
            # Lightweight trace for observability
            logger.log_agent_progress("RETRIEVAL", "policy_collections_applied", f"agent={agent_key} allowed={allowed_cols} eff_cols={collections}")
            # Emit enhanced telemetry fields for analysis
            from mas_legislative.utils.telemetry import telemetry as _tel
            _tel.log("retrieval_policy", {
                "agent": agent_key,
                "allowed_cols": allowed_cols,
                "effective_cols": collections,
            })
        except Exception:
            pass
    except Exception:
        pass

    # Build per-collection payload filter map (DE/EU hints)
    payload_filter_map = None
    try:
        from mas_legislative.tools.query_planner import build_payload_filter as _build_pf
        spec = _build_pf(clean_q)
        # Split spec to per-collection filters
        if spec and isinstance(spec, dict) and spec.get("must"):
            pf_de = {"must": []}; pf_eu = {"must": []}
            for cond in spec.get("must", []):
                key = str(cond.get("key", ""))
                if key.startswith("parent_law.law_abbreviation"):
                    pf_de["must"].append(cond)
                elif key.startswith("parent_law.oj_reference"):
                    pf_eu["must"].append(cond)
            payload_filter_map = {}
            if pf_de["must"]:
                payload_filter_map[QDRANT_COLLECTION] = pf_de
            if pf_eu["must"]:
                payload_filter_map[EU_LAW_COLLECTION] = pf_eu
    except Exception:
        payload_filter_map = None

    # Bias eu_law and bundesgesetze weights based on markers when both are present
    ql = clean_q.lower()
    if (
        EU_LAW_COLLECTION in (collections or [])
        and QDRANT_COLLECTION in (collections or [])
        and any(k in ql for k in ["eu", "european", "richtlinie", "verordnung", "directive", "regulation", "grundrecht", "verfassung", "aeuv", "grch", "celex:"])
    ):
        try:
            import os as _os
            if str(_os.getenv("MAS_RETRIEVAL_MODE", "")).lower() != "intelligent":
                if weights is None or not weights:
                    weights = {c: (0.8 if c == EU_LAW_COLLECTION else 0.2) for c in collections}
                top_k = max(top_k, 24)
        except Exception:
            if weights is None or not weights:
                weights = {c: (0.8 if c == EU_LAW_COLLECTION else 0.2) for c in collections}
            top_k = max(top_k, 24)
    elif (
        EU_LAW_COLLECTION in (collections or []) and QDRANT_COLLECTION in (collections or [])
        and (
            ("§" in clean_q) or ("abs" in ql) or any(tok in ql for tok in ["gesetz", "verordnung", "bgb", "bsig", "gg"]) )
        and not any(k in ql for k in ["eur-lex", "celex", "aeuv", "tfeu", "eugh", "directive", "regulation", "richtlinie"])
    ):
        try:
            import os as _os
            if str(_os.getenv("MAS_RETRIEVAL_MODE", "")).lower() != "intelligent":
                if weights is None or not weights:
                    weights = {c: (0.8 if c == QDRANT_COLLECTION else 0.2) for c in collections}
                top_k = max(top_k, 24)
        except Exception:
            if weights is None or not weights:
                weights = {c: (0.8 if c == QDRANT_COLLECTION else 0.2) for c in collections}
            top_k = max(top_k, 24)

    # Respect global EU disable
    try:
        if str(os.getenv("DISABLE_EU_COLLECTION", "0")) == "1":
            collections = [c for c in collections if c != EU_LAW_COLLECTION] or [QDRANT_COLLECTION]
            if weights:
                weights = {k: v for k, v in (weights or {}).items() if k != EU_LAW_COLLECTION}
    except Exception:
        pass
    # Search all collections
    all_results = dual_collection_search(clean_q, collections, top_k, collection_weights=weights, payload_filter=payload_filter, payload_filter_map=payload_filter_map)
    try:
        from mas_legislative.utils.telemetry import telemetry as _tel
        _tel.log("retrieval_rank", {
            "agent": agent_key,
            "rerank_passes": int(get_retrieval_profile().get("rerank_passes", 1)),
            "top_k": top_k,
            "result_count": len(all_results or []),
        })
    except Exception:
        pass
    
    # Assess confidence based on score distribution and collection diversity
    confidence_metrics = _assess_search_confidence(all_results, collections)
    
    # Filter results by normalized confidence (stable across queries)
    high_confidence_results = [
        r for r in all_results 
        if float(r.get('normalized_score', r.get('weighted_score', 0.0)) or 0.0) >= confidence_threshold
    ]

    # Optional: Expand via inter-law references (cascade, conservative)
    ref_expansion_meta = {}
    try:
        if ENABLE_REFERENCE_EXPANSION and high_confidence_results:
            # Take top few seeds to extract references
            seeds = sorted(all_results, key=lambda x: float(x.get('normalized_score', x.get('weighted_score', 0.0)) or 0.0), reverse=True)[:3]
            ref_queries = _extract_reference_queries_from_results(seeds)
            if ref_queries:
                added = _expand_results_via_references(
                    base_results=all_results,
                    ref_queries=ref_queries,
                    collections=collections,
                    base_top_k=top_k,
                )
                if added and added.get('added_results'):
                    # Merge, dedupe by (id, source_collection)
                    seen = {(str(r.get('id')), r.get('source_collection')) for r in all_results}
                    for r in added['added_results']:
                        key = (str(r.get('id')), r.get('source_collection'))
                        if key not in seen:
                            all_results.append(r)
                            seen.add(key)
                    # Recompute high-confidence view after merge
                    high_confidence_results = [
                        r for r in all_results 
                        if float(r.get('normalized_score', r.get('weighted_score', 0.0)) or 0.0) >= confidence_threshold
                    ]
                ref_expansion_meta = {
                    "ref_expansion": True,
                    "ref_query_count": len(ref_queries),
                    "added_results": len(added.get('added_results', [])) if isinstance(added, dict) else 0,
                    "ref_queries": ref_queries[:6],
                }
    except Exception as _e:
        # Best-effort only; ignore failures silently
        ref_expansion_meta = {"ref_expansion": False, "error": "ref_expansion_failed"}
    
    search_assessment = {
        "results": all_results,
        "high_confidence_results": high_confidence_results,
        "confidence_metrics": confidence_metrics,
        "needs_additional_search": confidence_metrics.get("overall_confidence", 0) < confidence_threshold,
        "recommended_additional_collections": _recommend_additional_collections(clean_q, confidence_metrics, collections)
    }
    
    logger.log_agent_output("RETRIEVAL", "smart_collection_search", {
        "total_results": len(all_results),
        "high_confidence_results": len(high_confidence_results),
        "overall_confidence": confidence_metrics.get("overall_confidence", 0),
        "needs_additional_search": search_assessment["needs_additional_search"],
        "recommended_collections": search_assessment["recommended_additional_collections"]
    }, {**confidence_metrics, **ref_expansion_meta})
    
    return search_assessment


# ==============================
# Reference expansion (cascade)
# ==============================
def _extract_reference_queries_from_results(results: List[Dict]) -> List[str]:
    """Extract follow-up reference queries from top results.

    Prefers payload metadata (e.g., metadata.references). Falls back to regex over content
    to capture typical legal pinpoints (Art./§ + law hint).
    """
    out: List[str] = []
    try:
        import re
        for r in results or []:
            meta = r.get('metadata', {}) or {}
            parent = r.get('parent_law', {}) or {}
            law_hint = (parent.get('law_abbreviation') or meta.get('law_abbreviation') or '').strip()
            # 1) Structured references when available
            refs = meta.get('references')
            if isinstance(refs, (list, tuple)):
                for ref in refs:
                    if isinstance(ref, str) and ref.strip():
                        s = ref.strip()
                        if law_hint and re.match(r"^(§|Art\.)", s) and law_hint not in s:
                            s = f"{s} {law_hint}"
                        out.append(s)
            # 2) Heuristic extraction from content
            content = r.get('content') or ''
            # Statutory: § 13 [Abs. 1] [S. 2] [KSG]
            for m in re.finditer(r"§\s*\d+[a-zA-Z]*\s*(?:Abs\.?\s*\d+)?\s*(?:S\.?\s*\d+)?", content):
                s = m.group(0)
                if law_hint and law_hint not in s:
                    s = f"{s} {law_hint}"
                out.append(s)
            # Articles: Art. 23 [Abs. 1] [AEUV|GG|VO (EU)|RL (EU)]
            for m in re.finditer(r"Art\.?\s*\d+[a-zA-Z]*\s*(?:Abs\.?\s*\d+)?\s*(?:AEUV|GG|TFEU|VO\s*\(EU\)|RL\s*\(EU\))?", content):
                s = m.group(0)
                out.append(s)
    except Exception:
        pass
    # Deduplicate while preserving order and cap total
    seen = set()
    uniq: List[str] = []
    for q in out:
        if q and q not in seen:
            uniq.append(q)
            seen.add(q)
        if len(uniq) >= REFERENCE_EXPANSION_MAX_FOLLOWUPS:
            break
    return uniq


def _expand_results_via_references(
    *,
    base_results: List[Dict],
    ref_queries: List[str],
    collections: List[str],
    base_top_k: int,
) -> Dict[str, Any]:
    """Perform conservative follow-up searches based on reference queries and return added results.

    Deduplicates against base_results (by id+collection), keeps only items over a normalized score
    threshold to avoid noise. Limits total additions by REFERENCE_EXPANSION_MAX_FOLLOWUPS.
    """
    added: List[Dict] = []
    try:
        # Build a set of seen ids to avoid duplicates
        seen = {(str(r.get('id')), r.get('source_collection')) for r in base_results}
        # Use a smaller per-query k to avoid explosion
        per_k = max(4, min(8, base_top_k))
        for q in ref_queries[:REFERENCE_EXPANSION_MAX_FOLLOWUPS]:
            follow = dual_collection_search(q, collections, per_k)
            for r in follow:
                key = (str(r.get('id')), r.get('source_collection'))
                if key in seen:
                    continue
                # Keep only reasonably strong matches
                norm = float(r.get('normalized_score', r.get('weighted_score', r.get('score', 0.0))) or 0.0)
                if norm >= REFERENCE_EXPANSION_MIN_NORM_SCORE:
                    added.append(r)
                    seen.add(key)
                if len(added) >= REFERENCE_EXPANSION_MAX_FOLLOWUPS:
                    break
            if len(added) >= REFERENCE_EXPANSION_MAX_FOLLOWUPS:
                break
    except Exception:
        added = []
    return {"added_results": added, "queries": ref_queries}

def _assess_search_confidence(results: List[Dict], collections: List[str]) -> Dict[str, Any]:
    """
    Assess the confidence of search results.
    """
    if not results:
        return {"overall_confidence": 0.0, "collection_coverage": 0.0}
    
    # Calculate average score
    scores = [r.get("score", 0) for r in results if r.get("score")]
    avg_score = sum(scores) / len(scores) if scores else 0.0
    
    # Check collection coverage
    collection_sources = set()
    for result in results:
        source = result.get("source", "")
        if source:
            for collection in collections:
                if collection.lower() in source.lower():
                    collection_sources.add(collection)
    
    coverage = len(collection_sources) / len(collections) if collections else 0.0
    
    return {
        "overall_confidence": min(avg_score, 1.0),
        "collection_coverage": coverage,
        "result_count": len(results),
        "avg_score": avg_score
    }

def _recommend_additional_collections(query: str, confidence_metrics: Dict[str, Any], current_collections: List[str]) -> List[str]:
    """
    Recommend additional collections based on query and current performance.
    """
    recommendations = []
    
    # If EU law is mentioned but not in current collections
    if any(keyword in query.lower() for keyword in ["eu", "european", "richtlinie", "verordnung"]) and "eu_law" not in current_collections:
        recommendations.append("eu_law")
    
    # If constitutional law is mentioned but not in current collections
    if any(keyword in query.lower() for keyword in ["grundgesetz", "verfassung", "grundrecht"]) and "bundesgesetze" not in current_collections:
        recommendations.append("bundesgesetze")
    
    # If confidence is low, recommend all available collections
    if confidence_metrics.get("overall_confidence", 0.0) < 0.5:
        all_collections = ["bundesgesetze", "eu_law"]
        recommendations.extend([c for c in all_collections if c not in current_collections])
    
    return list(set(recommendations))


# =====================
# Robust retrieval loop
# =====================
def _generate_query_variants(query: str) -> List[str]:
    """
    Generate intelligent query variants for better retrieval coverage.
    """
    variants = [query]
    
    # Legal citation variants
    if any(keyword in query.lower() for keyword in ["art.", "§", "abs.", "satz"]):
        # Extract legal references and create variants
        art_match = re.search(r'art\.?\s*(\d+)', query, re.IGNORECASE)
        if art_match:
            art_num = art_match.group(1)
            variants.extend([
                f"Artikel {art_num}",
                f"Art. {art_num}",
                f"Article {art_num}"
            ])
    
    # EU law variants
    if any(keyword in query.lower() for keyword in ["eu", "european", "richtlinie", "verordnung"]):
        variants.extend([
            query.replace("EU", "European Union"),
            query.replace("Richtlinie", "Directive"),
            query.replace("Verordnung", "Regulation")
        ])
    
    # Constitutional law variants
    if any(keyword in query.lower() for keyword in ["grundgesetz", "verfassung", "grundrecht"]):
        variants.extend([
            query.replace("Grundgesetz", "Basic Law"),
            query.replace("Verfassung", "Constitution"),
            query.replace("Grundrecht", "Fundamental Right")
        ])
    
    # Remove duplicates while preserving order
    seen = set()
    unique_variants = []
    for variant in variants:
        if variant.lower() not in seen:
            seen.add(variant.lower())
            unique_variants.append(variant)
    
    return unique_variants


def robust_smart_collection_search(
    query: str,
    collections: List[str],
    top_k: int = TOP_K,
    confidence_threshold: float = 0.7,
    max_retries: int = 2,
    enable_deep_web: bool = True,
    payload_filter: Any = None,
) -> Dict[str, Any]:
    """
    Retry-aware retrieval with query variants, adaptive weights/top_k, and optional deep web fallback.

    Returns dict with keys: results, confidence_metrics, attempts, used_web, web_results, query_used.
    """
    # Load profile defaults
    try:
        prof = get_retrieval_profile()
        # Always align with profile to ensure mode-specific top_k applies
        top_k = int(prof.get("top_k_per_collection", top_k))
        max_retries = int(prof.get("max_retries", max_retries))
        enable_deep_web = bool(prof.get("enable_deep_web", enable_deep_web))
    except Exception:
        pass

    agent_tag = _current_agent_tag() or "RETRIEVAL"
    # Enforce agent collection policy and seed policy weights
    try:
        allowed_cols = get_agent_collections(agent_tag)
    except Exception:
        allowed_cols = []
    try:
        policy_weights = get_agent_collection_weights(agent_tag)
    except Exception:
        policy_weights = {}
    try:
        if allowed_cols:
            collections = [c for c in (collections or []) if c in allowed_cols] or list(allowed_cols)
        # Hard block EU collection if not allowed by policy
        if (EU_LAW_COLLECTION in (collections or [])) and (not allowed_cols or (EU_LAW_COLLECTION not in allowed_cols)):
            collections = [c for c in (collections or []) if c != EU_LAW_COLLECTION] or [QDRANT_COLLECTION]
        try:
            logger.log_agent_progress("RETRIEVAL", "policy_collections_applied", f"agent={agent_tag} allowed={allowed_cols} eff_cols={collections}")
        except Exception:
            pass
    except Exception:
        pass
    # Capture and print current budget snapshot for this agent
    _budget_snapshot: Dict[str, Any] = {}
    try:
        from mas_legislative.utils import supervisor as _sup
        _budget_snapshot = _sup.snapshot(agent_tag)
        _sup.log_snapshot(agent_tag)
    except Exception:
        _budget_snapshot = {}
    logger.log_agent_start("RETRIEVAL", "robust_smart_collection_search", {
        "collections": collections,
        "top_k": top_k,
        "confidence_threshold": confidence_threshold,
        "max_retries": max_retries,
        "by_agent": agent_tag,
        "budget": _budget_snapshot,
    })
    try:
        from mas_legislative.utils.telemetry import telemetry as _tel
        _tel.log_retrieval({
            "agent": agent_tag,
            "collections": collections,
            "top_k": top_k,
            "confidence_threshold": confidence_threshold,
            "max_retries": max_retries,
        })
        _tel.log_retrieval_policy(agent=agent_tag, allowed_cols=allowed_cols or [], effective_cols=collections or [], policy_weights=policy_weights or {})
    except Exception:
        pass

    # Idempotency/cooldown: avoid identical repeated attempts within TTL window
    try:
        # Stronger dedupe key: include normalized query, sorted cols, top_k, and profile name
        try:
            prof = get_retrieval_profile()
            prof_name = str(os.getenv("MAS_RETRIEVAL_MODE", "")) or "profile"
        except Exception:
            prof_name = "profile"
        from hashlib import sha1 as _sha1
        norm_q = (query or "").strip().lower()
        _idem_sig = f"{agent_tag}|{','.join(sorted(collections or []))}|k={top_k}|{prof_name}|{norm_q}"
        _idem_key = _sha1(_idem_sig.encode("utf-8")).hexdigest()
        now = _now_ts()
        # prune old
        try:
            while len(_RECENT_REQUESTS) > _RECENT_MAX:
                _RECENT_REQUESTS.popitem(last=False)
        except Exception:
            pass
        last_ts = _RECENT_REQUESTS.get(_idem_key)
        # Increase cooldown window for aggressive retrievers
        try:
            cd = float(os.getenv("RETRIEVAL_COOLDOWN_S", "2.5"))
        except Exception:
            cd = _RETRIEVAL_COOLDOWN_S
        if last_ts is not None and (now - float(last_ts)) < cd:
            try:
                logger.log_agent_progress("RETRIEVAL", "cooldown_skip", f"key={_idem_key[:8]} dt={(now - float(last_ts)):.2f}s")
            except Exception:
                pass
            return {
                "results": [],
                "confidence_metrics": {"overall_confidence": 0.0, "collection_coverage": 0.0, "result_count": 0, "avg_score": 0.0},
                "attempts": [],
                "used_web": False,
                "web_results": [],
                "query_used": query,
                "reason_for_skip": "cooldown_duplicate",
                "by_agent": agent_tag,
            }
        _RECENT_REQUESTS[_idem_key] = now
    except Exception:
        pass

    # Early budget check: if Qdrant budget is exhausted, skip end-to-end to avoid repeated attempts
    try:
        from mas_legislative.utils import supervisor as _sup
        if not _sup.allow_qdrant(agent_tag):
            try:
                b = _sup.snapshot(agent_tag)
            except Exception:
                b = {}
            logger.log_agent_progress("RETRIEVAL", "qdrant_budget_exhausted", f"Skipping retrieval due to supervisor budget (by_agent={agent_tag}) budgets={b}")
            cm = {"overall_confidence": 0.0, "collection_coverage": 0.0, "result_count": 0, "avg_score": 0.0}
            return {
                "results": [],
                "confidence_metrics": cm,
                "attempts": [],
                "used_web": False,
                "web_results": [],
                "query_used": query,
                "reason_for_skip": "qdrant_budget_exhausted",
                "budget_exhausted": True,
                "by_agent": agent_tag,
                "budget": b,
            }
    except Exception:
        pass

    attempts: List[Dict[str, Any]] = []
    best: Dict[str, Any] = {"results": [], "confidence_metrics": {"overall_confidence": 0.0}}

    # Initial attempt using existing smart search
    initial = smart_collection_search(query, collections, top_k, confidence_threshold, payload_filter=payload_filter)
    attempts.append({"query": query, "confidence": initial["confidence_metrics"].get("overall_confidence", 0.0), "results": len(initial.get("results", []))})
    best = initial
    if initial["confidence_metrics"].get("overall_confidence", 0.0) >= confidence_threshold:
        initial.update({"attempts": attempts, "used_web": False, "web_results": [], "query_used": query})
        return initial

    # Adaptive retry loop with strategy selection, expansion and reranking
    # Load profile knobs (with safe defaults)
    try:
        prof = get_retrieval_profile()
        reranker_topn = int(prof.get("reranker_topn", 20))
        hybrid_prefetch_multiplier = float(prof.get("hybrid_prefetch_multiplier", 2.0))
        enable_dense_cosine_rescore = bool(int(prof.get("enable_dense_cosine_rescore", 1)))
        rerank_passes = int(prof.get("rerank_passes", 1))
    except Exception:
        reranker_topn = 20
        hybrid_prefetch_multiplier = 2.0
        enable_dense_cosine_rescore = True
        rerank_passes = 1

    # Classify and select strategy
    query_type = _classify_query_type(query)
    perf_data = get_retrieval_performance()
    strategy_cfg = _select_retrieval_strategy(query_type, collections, perf_data)

    # Build expanded query set with law-hint awareness (single primary variant preferred)
    expanded = _expand_query_intelligently(query, query_type, retrieved_context=initial.get("results") if 'initial' in locals() else None)
    cur_top_k = max(top_k, 8)
    # Establish base weights from policy and adjust top_k / max_retries conservatively per mode
    base_weights: Dict[str, float] = {}
    try:
        # Tighten retries in intelligent mode for efficiency unless profile overrides
        try:
            prof = get_retrieval_profile()
            max_retries = int(prof.get("max_retries", max_retries))
            top_k = int(prof.get("top_k_per_collection", top_k))
        except Exception:
            pass
        if isinstance(policy_weights, dict) and policy_weights:
            # normalize
            s = float(sum(policy_weights.get(c, 0.0) for c in collections)) or 0.0
            if s > 0.0:
                base_weights = {c: float(policy_weights.get(c, 0.0)) / s for c in collections}
            else:
                base_weights = {c: 1.0 / float(len(collections) or 1) for c in collections}
        else:
            base_weights = {c: 1.0 / float(len(collections) or 1) for c in collections}
    except Exception:
        base_weights = {c: 1.0 / float(len(collections) or 1) for c in collections}

    # Retry only when strategy changes structurally (collections/top_k/reranker). Otherwise cap to 1.
    structural_retry_possible = False
    try:
        structural_retry_possible = bool(
            (len(set(collections or [])) > 1) or
            (reranker_topn != int(get_retrieval_profile().get("reranker_topn", reranker_topn))) or
            (cur_top_k != top_k)
        )
    except Exception:
        structural_retry_possible = False
    effective_retry_cap = max(1, max_retries if structural_retry_possible else 1)

    for i, q in enumerate(expanded[:max(1, effective_retry_cap)]):
        try:
            # Adjust weights heuristically + strategy weights
            weights = dict(base_weights)
            strat_w = strategy_cfg.get("collection_weights", {c: 1.0 for c in collections})
            for c in collections:
                try:
                    weights[c] = float(weights.get(c, 0.0)) * float(strat_w.get(c, 1.0))
                except Exception:
                    pass
            ql = q.lower()
            if any(k in ql for k in ["eu", "european", "richtlinie", "verordnung", "aeuv", "grch"]):
                weights = {c: (weights.get(c, 1.0) * (1.6 if c == EU_LAW_COLLECTION else 1.0)) for c in collections}

            # Prefetch more than we need, then rerank
            prefetch_k = max(1, int(cur_top_k * hybrid_prefetch_multiplier))
            raw = dual_collection_search(q, collections, prefetch_k, collection_weights=weights, payload_filter=payload_filter)
            if not raw:
                raise RuntimeError("empty_results")

            # Optional dense rescore + enforced reranker
            results_seq = raw
            if enable_dense_cosine_rescore:
                try:
                    results_seq = _apply_reranker(q, results_seq, top_k=reranker_topn)
                except Exception:
                    pass
            # Always run reranker passes to comply with "reranker always active"
            for _ in range(max(1, rerank_passes)):
                results_seq = _apply_reranker(q, results_seq, top_k=reranker_topn)

            # Final selection
            final_k = min(cur_top_k, len(results_seq))
            results = results_seq[:final_k]

            cm = _assess_search_confidence(results, collections)
            attempts.append({
                "query": q,
                "confidence": cm.get("overall_confidence", 0.0),
                "results": len(results),
                "top_k": final_k,
                "strategy": strategy_cfg.get("strategy", "hybrid"),
                "query_type": query_type
            })
            _track_retrieval_performance("hybrid", strategy_cfg.get("strategy", "hybrid"), True, query_type, False)

            # Keep the best
            if cm.get("overall_confidence", 0.0) > best["confidence_metrics"].get("overall_confidence", 0.0):
                best = {
                    "results": results,
                    "high_confidence_results": [r for r in results if r.get("weighted_score", r.get("score", 0)) >= confidence_threshold],
                    "confidence_metrics": cm,
                    "needs_additional_search": cm.get("overall_confidence", 0.0) < confidence_threshold,
                    "recommended_additional_collections": _recommend_additional_collections(q, cm, collections),
                }

            if cm.get("overall_confidence", 0.0) >= confidence_threshold:
                best.update({
                    "attempts": attempts,
                    "used_web": False,
                    "web_results": [],
                    "query_used": q,
                    "strategy_used": strategy_cfg.get("strategy", "hybrid"),
                    "query_type": query_type
                })
                return best
        except Exception as err:
            _track_retrieval_performance("hybrid", strategy_cfg.get("strategy", "hybrid"), False, query_type, False)
            logger.log_error("RETRIEVAL", err, {"action": "adaptive_retry", "query": q})
        finally:
            cur_top_k = min(cur_top_k + 4, 24)

        # Pinpoint repair seeds (post-pass inside loop): if no obvious pinpoints yet, add targeted probes
        try:
            def _has_pinpoints(res: List[Dict]) -> bool:
                if not res:
                    return False
                for r in res[:5]:
                    m = r.get("metadata", {}) or {}
                    if any(k in m for k in ("pinpoint", "anchor", "paragraph_number", "article", "ecli", "celex")):
                        return True
                return False
            if not _has_pinpoints(best.get("results", [])):
                repair_seeds: List[str] = []
                if re.search(r"\b(RL|VO)\s*\(EU\)|CELEX|AEUV|TFEU|Richtlinie|Verordnung", query, flags=re.IGNORECASE):
                    repair_seeds.extend(["CELEX:32022L2555", "Art. 23 AEUV"])  # gentle EU probes
                else:
                    # Only add DE generic probes when query is clearly DE‑context, avoid polluting EU runs
                    repair_seeds.extend(["§ 1 GG", "§ 4 KSG"])  # generic DE probes
                for seed in repair_seeds[:2]:
                    for col in collections:
                        try:
                            probe = dual_collection_search(seed, [col], max(6, top_k//2))
                            if probe:
                                # merge top 1–2 probes into best results
                                best["results"] = (best.get("results", []) + probe[:2])[:max(10, final_k)]
                        except Exception:
                            pass
        except Exception:
            pass

    # Deep web fallback (force when confidence below env threshold or needs_additional_search True)
    web_results: List[Dict[str, Any]] = []
    # Read env threshold (default 0.35)
    try:
        import os as _os
        web_tau = float(_os.getenv("WEB_FALLBACK_MIN_CONF", "0.35"))
    except Exception:
        web_tau = 0.35
    force_web = (
        enable_deep_web and (
            (best.get("confidence_metrics", {}).get("overall_confidence", 0.0) < web_tau) or bool(best.get("needs_additional_search"))
        )
    )
    # If Qdrant budget is exhausted already, avoid escalating to web unless explicitly allowed by supervisor
    if force_web:
        try:
            from mas_legislative.utils import supervisor as _sup
            at = agent_tag
            # If qdrant is not allowed and web is also not allowed, then skip web fallback entirely
            if (not _sup.allow_qdrant(at)) and (not _sup.allow_web(at)):
                force_web = False
                try:
                    b2 = _sup.snapshot(at)
                except Exception:
                    b2 = {}
                logger.log_agent_progress("RETRIEVAL", "web_skip_due_to_budget", f"Qdrant+Web budgets exhausted; skipping web fallback (by_agent={at}) budgets={b2}")
        except Exception:
            pass
    if force_web:
        # Supervisor-gated web fallback
        try:
            from mas_legislative.utils import supervisor as _sup
            agent_tag = _current_agent_tag() or "RETRIEVAL"
            if not _sup.allow_web(agent_tag):
                force_web = False
        except Exception:
            pass
    if force_web:
        try:
            from mas_legislative.tools.tavily_search import TavilyLegalSearch
            tav = TavilyLegalSearch()
            if tav.available:
                # Use the best variant for web search
                best_query = attempts[-1]["query"] if attempts else query
                # Prefer authoritative domains when confidence is low
                context_hint = "EU/DE Gesetzgebung Rechtsentwicklung; official domains preferred (eur-lex, curia, gesetze-im-internet, bverfg, juris)"
                web_pack = tav.search_specific_legal_topic(best_query, context=context_hint)
                web_results = web_pack.get("results", []) if isinstance(web_pack, dict) else []
                # Log snapshot for visibility
                try:
                    from mas_legislative.utils import supervisor as _sup
                    _sup.log_snapshot(_current_agent_tag() or "RETRIEVAL")
                except Exception:
                    pass
                if web_results:
                    logger.log_agent_output("RETRIEVAL", "web_fallback_invoked", {
                        "confidence": best.get("confidence_metrics", {}).get("overall_confidence", 0.0),
                        "results": len(web_results),
                        "query": best_query
                    })
        except Exception as e:
            logger.log_error("RETRIEVAL", e, {"action": "deep_web_fallback"})

    best.update({
        "attempts": attempts,
        "used_web": bool(web_results),
        "web_results": web_results,
        "query_used": attempts[-1]["query"] if attempts else query,
    })

    # Log final budgets too
    try:
        from mas_legislative.utils import supervisor as _sup
        _budget_end = _sup.snapshot(agent_tag)
    except Exception:
        _budget_end = {}
    logger.log_agent_output("RETRIEVAL", "robust_smart_collection_search", {
        "final_confidence": best["confidence_metrics"].get("overall_confidence", 0.0),
        "attempt_count": len(attempts),
        "used_web": bool(web_results),
        "results": len(best.get("results", [])),
        "by_agent": agent_tag,
        "budget": _budget_end,
    }, {"attempts": attempts, "by_agent": agent_tag, "budget": _budget_end})
    try:
        from mas_legislative.utils.telemetry import telemetry as _tel
        _tel.log_retrieval_diagnostics(
            duplicate_embeddings_count=max(0, int(_EMBED_STATS.get("sanitized", 0)) - int(_EMBED_STATS.get("cache_hits", 0))),
            reason_for_skip=str(best.get("reason_for_skip", "")),
            guidance_applied={},
            sources={
                "results": len(best.get("results", [])),
                "attempts": len(attempts),
            }
        )
        _tel.log("retrieval_end_ext", {
            "agent": agent_tag,
            "attempts": len(attempts),
            "used_web": bool(web_results),
            "final_confidence": best["confidence_metrics"].get("overall_confidence", 0.0),
            "rerank_passes": int(get_retrieval_profile().get("rerank_passes", 1)),
        })
    except Exception:
        pass

    return best


def deep_web_research(query: str, max_results: int = 6) -> List[Dict[str, Any]]:
    """Dedicated deep web research: Tavily advanced search with legal domains.
    Supervisor-style retries: vary topics/operators/domains on 0 results.
    Returns list of {title, url, snippet}.
    """
    try:
        # Use convenience function to avoid calling the instance directly
        from mas_legislative.tools.tavily_search import search_legal_topic
    except Exception:
        return []

    def _pack(res: Dict[str, Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for r in (res.get("results") or []):
            if isinstance(r, dict):
                out.append({
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "snippet": (r.get("content", "") or "")[:280]
                })
        return out

    # Strategy pools
    domain_groups = [
        ["bverfg.de", "eur-lex.europa.eu"],
        ["curia.europa.eu", "juris.de"],
        ["gesetze-im-internet.de", "bundestag.de"],
    ]
    topic_variants = [
        query,
        f"{query} verfassungsrechtliche Bewertung",
        f"{query} Rechtsprechung",
        f"{query} Kommentar Auslegung",
    ]

    # Heuristic law hint from current PDF path for bare anchors like "§ 1 Abs. 2"
    law_hint = ""
    try:
        pdf_path = os.getenv("CURRENT_PDF_PATH", "")
        pflat = (pdf_path or "").lower()
        # Keep neutral: only infer GG (constitutional) generically; avoid specific statute names
        if "grundgesetz" in pflat or "bverfg" in pflat or "gg" in pflat:
            law_hint = "GG"
    except Exception:
        law_hint = ""
    import re as _re
    if _re.match(r"^(?:art\.|§)\s*", query, flags=_re.IGNORECASE) and law_hint:
        topic_variants = topic_variants + [f"{query} {law_hint}"]

    results: List[Dict[str, Any]] = []
    for topics in topic_variants:
        # progressively widen operators/domains
        for domains in domain_groups:
            if len(results) >= max_results:
                break
            topic_with_sites = f"{topics} site:" + " OR site:".join(domains)
            try:
                ctx = f"Deep web legal research{(' | LAW_HINT:'+law_hint) if law_hint else ''}"
                res = search_legal_topic(topic_with_sites, context=ctx)
                packed = _pack(res)
                results.extend([x for x in packed if x])
            except Exception:
                continue
        if len(results) >= max_results:
            break

    # If still too few results, perform one broad query without site restriction
    if len(results) < max_results:
        try:
            broad_res = search_legal_topic(query, context="Deep web legal research (broad)")
            results.extend(_pack(broad_res))
        except Exception:
            pass

    return results[:max_results]

# Additional utility functions for collection management
def get_available_collections() -> List[str]:
    """Get list of available collections"""
    try:
        response = requests.get(f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections")
        if response.status_code == 200:
            collections_data = response.json()
            return [col["name"] for col in collections_data.get("result", {}).get("collections", [])]
        else:
            logger.log_error("RETRIEVAL", Exception(f"Failed to get collections: {response.status_code}"), {})
            return [QDRANT_COLLECTION]  # Fallback to default
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {"action": "get_available_collections"})
        return [QDRANT_COLLECTION]  # Fallback to default

def validate_collection_access(collections: List[str]) -> Dict[str, bool]:
    """Validate access to specified collections"""
    available_collections = get_available_collections()
    return {col: col in available_collections for col in collections}

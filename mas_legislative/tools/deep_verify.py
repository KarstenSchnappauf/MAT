"""
Lightweight Deep Verification utilities:
- NLI-style conflict check between claims and web sources
- Helpers to extract claims and project ECLI/Rn from fetched pages into findings

Design goals:
- No heavy dependencies; prefer OpenAI API if available, else heuristic fallback
- Deterministic, auditable outputs suitable for RFI/audit trails
"""

from __future__ import annotations

from typing import List, Dict, Any, Tuple
import os
import re

try:
    from openai import OpenAI  # type: ignore
except Exception:
    OpenAI = None  # type: ignore


def _make_openai() -> Any:
    try:
        api_key = os.getenv("OPENAI_API_KEY", "")
        if not api_key or OpenAI is None:
            return None
        return OpenAI(api_key=api_key)
    except Exception:
        return None


def _simple_contradiction(a: str, b: str) -> bool:
    """Very small lexical heuristic as a last resort.
    Detects negation conflicts on the same key tokens.
    """
    try:
        a_low = (a or "").lower()
        b_low = (b or "").lower()
        # crude negation markers
        neg = ["nicht", "keine", "kein", "ohne", "verneint"]
        pos = ["muss", "soll", "ist", "erforderlich", "verpflichtet"]
        def _has_any(s: str, toks: List[str]) -> bool:
            return any(t in s for t in toks)
        # shared legal tokens (rough)
        shared = set(re.findall(r"\b(art\.?\s*\d+|§\s*\d+|rn\.?\s*\d+|aeuv|gg|nis\-?2|bsi[g]?)\b", a_low)) & \
                 set(re.findall(r"\b(art\.?\s*\d+|§\s*\d+|rn\.?\s*\d+|aeuv|gg|nis\-?2|bsi[g]?)\b", b_low))
        if not shared:
            # fall back to noun overlap
            shared = set(re.findall(r"\b[A-Za-zÄÖÜäöü]{5,}\b", a_low)) & set(re.findall(r"\b[A-Za-zÄÖÜäöü]{5,}\b", b_low))
        if not shared:
            return False
        return (_has_any(a_low, neg) and _has_any(b_low, pos)) or (_has_any(b_low, neg) and _has_any(a_low, pos))
    except Exception:
        return False


def nli_pairwise_conflicts(claim: str, sources: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute a simple pairwise conflict matrix between claim and sources.

    Returns: {
      'has_conflict': bool,
      'decisions': [ {'url': str, 'label': 'entails'|'contradicts'|'unknown', 'score': float} ],
      'model': str
    }
    """
    decisions: List[Dict[str, Any]] = []
    client = _make_openai()
    model_used = "heuristic"
    for s in (sources or [])[:8]:
        url = str(s.get("url", ""))
        text = str(s.get("content", "")) or str(s.get("excerpt", ""))
        label = "unknown"
        score = 0.5
        try:
            if client is not None:
                # Compact prompt; short budget to control cost
                model_used = os.getenv("NLI_MODEL", "gpt-5")
                sys_msg = (
                    "You are a legal NLI verifier. Classify if the source TEXT entails or contradicts the CLAIM. "
                    "Return only one of: entails|contradicts|unknown."
                )
                user = f"CLAIM:\n{claim}\n\nTEXT:\n{text[:1600]}"
                resp = client.chat.completions.create(
                    model=model_used,
                    messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": user}],
                    temperature=1,
                    max_tokens=4,
                )
                # Token accounting for non-LangChain path
                try:
                    from mas_legislative.utils.audit import record_llm_token_usage
                    record_llm_token_usage(sys_msg + "\n\n" + user, resp)
                except Exception:
                    pass
                out = (resp.choices[0].message.content or "").strip().lower()
                if "entail" in out:
                    label, score = "entails", 0.95
                elif "contradict" in out or "widerspruch" in out:
                    label, score = "contradicts", 0.95
                else:
                    label, score = "unknown", 0.5
            else:
                # heuristic fallback
                label = "contradicts" if _simple_contradiction(claim, text) else "unknown"
                score = 0.8 if label == "contradicts" else 0.5
        except Exception:
            label, score = "unknown", 0.5
        decisions.append({"url": url, "label": label, "score": score})
    has_conflict = any(d.get("label") == "contradicts" for d in decisions)
    # Telemetry hook: report decisions summary
    try:
        from mas_legislative.utils.logger import logger
        ent = sum(1 for d in decisions if d.get("label") == "entails")
        con = sum(1 for d in decisions if d.get("label") == "contradicts")
        unk = sum(1 for d in decisions if d.get("label") == "unknown")
        logger.log_agent_output("DEEP_VERIFY", "nli_pairwise_conflicts", {"entails": ent, "contradicts": con, "unknown": unk, "model": model_used})
    except Exception:
        pass
    return {"has_conflict": has_conflict, "decisions": decisions, "model": model_used}


def inject_ecli_rn_from_web(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Project detected ECLI/Rn from web_research_results into finding.citations/details.
    Non-destructive enrichment.
    """
    out: List[Dict[str, Any]] = []
    for f in findings:
        try:
            d = dict(f)
            det = d.get("details") or {}
            wr = d.get("web_research_results") or []
            add: List[str] = []
            for it in wr:
                ext = (it.get("extracted_citations") or {}) if isinstance(it, dict) else {}
                ecli = ext.get("ecli")
                rns = ext.get("rns") or []
                if ecli:
                    if rns:
                        add.append(f"{ecli} Rn. {rns[0]}")
                    else:
                        add.append(ecli)
            if add:
                d.setdefault("citations", [])
                for c in add:
                    if c not in d["citations"]:
                        d["citations"].append(c)
                det = dict(det)
                det.setdefault("citations", [])
                for c in add:
                    if c not in det["citations"]:
                        det["citations"].append(c)
                d["details"] = det
            out.append(d)
        except Exception:
            out.append(f)
    return out



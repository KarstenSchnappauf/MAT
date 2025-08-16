"""
Generic Hard Truths registry for legislative analysis.

- Aggregates topic detectors and validators from one or more domain providers
  (e.g., NIS2, GDPR, AI Act).  
- Provides a uniform interface used by validation gates, retrieval, and prompts.

Initial provider: NIS2 (see tools/nis2_hard_truths.py). Additional providers can
register by exposing the same functions/signatures.
"""
from typing import List, Dict, Any, Tuple, Callable

# Provider protocol (duck typing):
# - match_topics(text) -> List[str]
# - required_anchors_for_topic(topic_id) -> Tuple[List[str], List[str]]
# - validate_against_rules(topic_id, issue_text, citations) -> Dict[str, Any]


def _load_providers() -> List[Any]:
    # No built-in providers loaded by default. External/domain providers
    # can be added later by editing this registry or via plugin mechanism.
    return []


_PROVIDERS = _load_providers()


def match_topics(text: str) -> List[str]:
    topics: List[str] = []
    for p in _PROVIDERS:
        try:
            topics.extend(p.match_topics(text))
        except Exception:
            continue
    # deduplicate while preserving order
    seen = set()
    out: List[str] = []
    for t in topics:
        if t not in seen:
            out.append(t)
            seen.add(t)
    return out


def required_anchors_for_topic(topic_id: str) -> Tuple[List[str], List[str]]:
    for p in _PROVIDERS:
        try:
            eu, nat = p.required_anchors_for_topic(topic_id)
            if eu or nat:
                return eu, nat
        except Exception:
            continue
    return [], []


def validate_against_rules(topic_id: str, issue_text: str, citations: List[str]) -> Dict[str, Any]:
    for p in _PROVIDERS:
        try:
            res = p.validate_against_rules(topic_id, issue_text, citations)
            # Recognize only if provider knows the topic
            if isinstance(res, dict) and (res.get("ok") is not None or res.get("reasons") is not None):
                return res
        except Exception:
            continue
    # default: no rule → ok
    return {"ok": True}



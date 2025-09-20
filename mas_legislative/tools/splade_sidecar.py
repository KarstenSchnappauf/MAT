from __future__ import annotations

import os
import json
import hashlib
from typing import Dict, List, Tuple, Optional, Any

import numpy as np
import torch

from mas_legislative.utils.logger import AgentLogger


logger = AgentLogger()


_SPLADE_MODEL_NAME = os.getenv("SPLADE_MODEL", "naver/splade-cocondenser-ensembledistil")
_SPLADE_DEVICE = os.getenv("SPLADE_DEVICE", ("cuda" if torch.cuda.is_available() else "cpu"))
_SPLADE_MAX_LENGTH = int(os.getenv("SPLADE_MAX_LENGTH", "256"))
_SPLADE_TOP_TOKENS = int(os.getenv("SPLADE_TOP_TOKENS", "64"))
_SPLADE_CACHE_DIR = os.getenv("SPLADE_CACHE_DIR", os.path.join(os.path.dirname(__file__), "..", "reports", "telemetry", "splade_cache"))


_tokenizer: Optional[Any] = None
_model: Optional[Any] = None
_SPLADE_UNAVAILABLE: bool = False


def _ensure_cache_dir() -> None:
    try:
        os.makedirs(_SPLADE_CACHE_DIR, exist_ok=True)
    except Exception:
        pass


def _load_model() -> Tuple[Any, Any]:
    global _tokenizer, _model
    if _SPLADE_UNAVAILABLE:
        raise RuntimeError("SPLADE unavailable due to previous import failure")
    if _tokenizer is None or _model is None:
        try:
            logger.log_agent_progress("RETRIEVAL", "splade_model_loading", f"model={_SPLADE_MODEL_NAME} device={_SPLADE_DEVICE}")
            # Lazy import to avoid global import failures bubbling up repeatedly
            from transformers import AutoTokenizer, AutoModelForMaskedLM  # type: ignore
            _tokenizer = AutoTokenizer.from_pretrained(_SPLADE_MODEL_NAME)
            _model = AutoModelForMaskedLM.from_pretrained(_SPLADE_MODEL_NAME)
            _model.eval().to(_SPLADE_DEVICE)
        except Exception as e:
            try:
                logger.log_error("RETRIEVAL", e, {"action": "splade_transformers_import_failed"})
            except Exception:
                pass
            # Mark unavailable for the remainder of the process
            _tokenizer = None
            _model = None
            globals()["_SPLADE_UNAVAILABLE"] = True
            raise
    return _tokenizer, _model  # type: ignore[return-value]


def _hash_text(text: str) -> str:
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def _tok_str(tok_id: int, tokenizer: AutoTokenizer) -> str:
    t = tokenizer.convert_ids_to_tokens([tok_id])[0]
    return t


def _is_special(tok_id: int, tokenizer: AutoTokenizer) -> bool:
    s = tokenizer.special_tokens_map
    special_ids = set(tokenizer.all_special_ids or [])
    return (tok_id in special_ids) or any(t in s.values() for t in [tok_id])


def encode_text_to_sparse(text: str, *, top_k: int = None) -> Dict[str, float]:
    """Encode a text into a SPLADE-like sparse vector.

    Implementation: simple masked LM approach with ReLU on logits and log(1+.)
    pooled per-vocab via max over sequence positions.
    """
    top_k = top_k or _SPLADE_TOP_TOKENS
    if not text:
        return {}
    tok, mdl = _load_model()
    with torch.no_grad():
        batch = tok(
            (text or "").strip(),
            truncation=True,
            max_length=_SPLADE_MAX_LENGTH,
            padding=False,
            return_tensors="pt",
        )
        batch = {k: v.to(_SPLADE_DEVICE) for k, v in batch.items()}
        out = mdl(**batch)
        logits = out.logits  # [1, seq, vocab]
        # Non-negative activations and log-saturation per SPLADE spirit
        # Pool across sequence by max to emphasize strongest evidence
        relu_logits = torch.relu(logits)
        pooled = torch.log1p(torch.max(relu_logits, dim=1).values).squeeze(0)  # [vocab]
        # Convert to CPU numpy for further processing
        scores = pooled.detach().cpu().numpy().astype(np.float32)
        # Take top-k non-special tokens
        # Build a candidate list
        top_indices = np.argpartition(scores, -min(top_k, scores.shape[0]))[-min(top_k, scores.shape[0]):]
        # Final sort
        top_indices = top_indices[np.argsort(scores[top_indices])[::-1]]
        result: Dict[str, float] = {}
        for vid in top_indices:
            if _is_special(int(vid), tok):
                continue
            token_str = _tok_str(int(vid), tok)
            if not token_str or token_str.strip() == "":
                continue
            val = float(scores[vid])
            if val <= 0:
                continue
            # Keep only a small set and normalize later during dot product
            result[token_str] = val
        return result


def sparse_dot(query_vec: Dict[str, float], doc_vec: Dict[str, float]) -> float:
    if not query_vec or not doc_vec:
        return 0.0
    score = 0.0
    # Normalize by L2 to keep values within comparable ranges
    def _l2(v: Dict[str, float]) -> float:
        return float(np.sqrt(np.sum([float(x) * float(x) for x in v.values()]) + 1e-8))
    qn = _l2(query_vec)
    dn = _l2(doc_vec)
    if qn <= 0.0 or dn <= 0.0:
        return 0.0
    shared = set(query_vec.keys()) & set(doc_vec.keys())
    for k in shared:
        score += float(query_vec[k]) * float(doc_vec[k])
    return float(score / (qn * dn))


def _doc_cache_path(collection: str, doc_id: str) -> str:
    _ensure_cache_dir()
    name = f"{(collection or 'c')}_{(doc_id or 'id')}.json"
    return os.path.join(_SPLADE_CACHE_DIR, name)


def get_doc_vector(collection: str, doc_id: str, text: str, *, allow_build: bool = True) -> Dict[str, float]:
    """Load a precomputed doc sparse vector, or build and persist it if missing."""
    p = _doc_cache_path(collection, doc_id)
    try:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return {str(k): float(v) for k, v in data.items()}
    except Exception:
        pass
    if not allow_build:
        return {}
    vec = encode_text_to_sparse(text or "")
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(vec, f, ensure_ascii=False)
    except Exception:
        pass
    return vec


def score_topn(query: str, results: List[Dict[str, any]], *, top_tokens: int = None) -> Dict[str, float]:
    """Compute SPLADE sparse-dot scores for provided Top-N results.

    results: expects items with keys {"id" or "doc_id", "collection", "content"}
    Returns mapping doc_id -> score in [0, 1]-ish range.
    """
    top_tokens = top_tokens or _SPLADE_TOP_TOKENS
    try:
        q_vec = encode_text_to_sparse(query, top_k=top_tokens)
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {"action": "splade_query_encode_failed"})
        return {}
    scores: Dict[str, float] = {}
    for r in (results or []):
        doc_id = str(r.get("doc_id", r.get("id", "")))
        if not doc_id:
            continue
        collection = str(r.get("collection", ""))
        text = str(r.get("content", ""))
        try:
            d_vec = get_doc_vector(collection, doc_id, text, allow_build=True)
            s = sparse_dot(q_vec, d_vec)
        except Exception as e:
            logger.log_error("RETRIEVAL", e, {"action": "splade_doc_score_failed", "doc_id": doc_id})
            s = 0.0
        scores[doc_id] = float(max(0.0, s))
    try:
        nonzero = int(sum(1 for v in scores.values() if float(v or 0.0) > 0.0))
        logger.log_agent_output("RETRIEVAL", "splade_score_topn_done", {
            "count_scored": int(len(scores)),
            "nonzero_count": nonzero,
        })
    except Exception:
        pass
    return scores


__all__ = [
    "encode_text_to_sparse",
    "sparse_dot",
    "get_doc_vector",
    "score_topn",
]



from __future__ import annotations

import os
from typing import Dict, List, Tuple, Optional

import numpy as np
import torch
from transformers import AutoTokenizer, AutoModel

from mas_legislative.utils.logger import AgentLogger


logger = AgentLogger()


_COLBERT_MODEL = os.getenv("COLBERT_MODEL", "bert-base-multilingual-cased")
_COLBERT_DEVICE = os.getenv("COLBERT_DEVICE", ("cuda" if torch.cuda.is_available() else "cpu"))
_COLBERT_MAX_LENGTH = int(os.getenv("COLBERT_MAX_LENGTH", "256"))


_tok: Optional[AutoTokenizer] = None
_mdl: Optional[AutoModel] = None


def _load_model() -> Tuple[AutoTokenizer, AutoModel]:
    global _tok, _mdl
    if _tok is None or _mdl is None:
        logger.log_agent_progress("RETRIEVAL", "colbert_model_loading", f"model={_COLBERT_MODEL} device={_COLBERT_DEVICE}")
        _tok = AutoTokenizer.from_pretrained(_COLBERT_MODEL)
        _mdl = AutoModel.from_pretrained(_COLBERT_MODEL)
        _mdl.eval().to(_COLBERT_DEVICE)
    return _tok, _mdl  # type: ignore[return-value]


def _encode(text: str) -> np.ndarray:
    if not text:
        return np.zeros((0, 768), dtype=np.float32)
    tok, mdl = _load_model()
    with torch.no_grad():
        batch = tok((text or "").strip(), truncation=True, max_length=_COLBERT_MAX_LENGTH,
                    return_tensors="pt", padding=False)
        batch = {k: v.to(_COLBERT_DEVICE) for k, v in batch.items()}
        out = mdl(**batch)
        hidden = out.last_hidden_state.squeeze(0)  # [seq, dim]
        # L2 normalize per token to approximate cosine via dot product
        hidden = torch.nn.functional.normalize(hidden, p=2, dim=-1)
        return hidden.detach().cpu().numpy().astype(np.float32)


def maxsim_score(query_text: str, doc_text: str) -> float:
    Q = _encode(query_text)
    D = _encode(doc_text)
    if Q.shape[0] == 0 or D.shape[0] == 0:
        return 0.0
    # ColBERT MaxSim: sum over query tokens of max dot(q_i, d_j)
    # Here vectors are normalized → dot ~ cosine
    # Compute matrix multiplication in tiles to reduce memory if needed
    try:
        sims = np.matmul(Q, D.T)  # [Tq, Td]
        per_q = np.max(sims, axis=1)  # [Tq]
        score = float(np.mean(per_q))  # scale by length for stability
        return max(0.0, score)
    except Exception:
        # Fallback: loop if matmul fails due to memory
        totals = []
        for i in range(Q.shape[0]):
            qi = Q[i]
            m = float(np.max(np.dot(D, qi)))
            totals.append(m)
        return float(np.mean(totals)) if totals else 0.0


def score_topn(query: str, results: List[Dict[str, any]]) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for r in (results or []):
        doc_id = str(r.get("doc_id", r.get("id", "")))
        if not doc_id:
            continue
        text = str(r.get("content", ""))
        try:
            s = maxsim_score(query, text)
        except Exception as e:
            logger.log_error("RETRIEVAL", e, {"action": "colbert_score_failed", "doc_id": doc_id})
            s = 0.0
        scores[doc_id] = float(max(0.0, s))
    try:
        nonzero = int(sum(1 for v in scores.values() if float(v or 0.0) > 0.0))
        logger.log_agent_output("RETRIEVAL", "colbert_score_topn_done", {
            "count_scored": int(len(scores)),
            "nonzero_count": nonzero,
        })
    except Exception:
        pass
    return scores


__all__ = [
    "maxsim_score",
    "score_topn",
]



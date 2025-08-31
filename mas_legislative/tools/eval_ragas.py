import os
import csv
import json
from typing import List, Dict, Any, Tuple

import numpy as np


def _load_pdf_text(pdf_path: str) -> str:
    from mas_legislative.tools.pdf_loader import load_pdf
    return load_pdf(pdf_path)


def _sentences(text: str) -> List[str]:
    # Simple German-sensitive split; keep it lightweight
    import re
    text = text.replace("\n", " ")
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", text)
    return [p.strip() for p in parts if len(p.strip()) > 0]


def _embed_sentences(sents: List[str]):
    # Use sentence-transformers (multilingual) when available; fallback to simple hashing
    try:
        from sentence_transformers import SentenceTransformer
        model_name = os.getenv("RAGAS_SENTENCE_MODEL", "sentence-transformers/paraphrase-multilingual-mpnet-base-v2")
        model = SentenceTransformer(model_name)
        emb = model.encode(sents, convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True)
        return emb
    except Exception:
        # Fallback: bag-of-words hashing to stable vectors
        import hashlib
        vecs = []
        for s in sents:
            h = hashlib.sha256(s.encode("utf-8")).digest()
            arr = np.frombuffer(h[:128], dtype=np.uint8).astype(np.float32)
            arr = arr / (np.linalg.norm(arr) + 1e-9)
            vecs.append(arr)
        return np.stack(vecs, axis=0)


def _cosine_matrix(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    if A.size == 0 or B.size == 0:
        return np.zeros((A.shape[0], B.shape[0]))
    return A @ B.T


def _chrf(sent_a: str, sent_b: str) -> float:
    try:
        from sacrebleu.metrics import CHRF
        chrf = CHRF(word_order=2)
        return float(chrf.sentence_score(sent_a, [sent_b]).score / 100.0)
    except Exception:
        return 0.0


def _bertscore(refs: List[str], cands: List[str]) -> float:
    try:
        from bert_score import score as bert_score
        P, R, F1 = bert_score(cands, refs, lang=os.getenv("RAGAS_BERT_LANG", "de"), rescale_with_baseline=True)
        return float(F1.mean().item())
    except Exception:
        return 0.0


def _nli_entails(premise: str, hypothesis: str) -> bool:
    # Prefer multilingual XNLI model; fallback to heuristic
    try:
        from transformers import AutoTokenizer, AutoModelForSequenceClassification
        import torch
        nli_model = os.getenv("RAGAS_NLI_MODEL", "joeddav/xlm-roberta-large-xnli")
        tok = AutoTokenizer.from_pretrained(nli_model)
        mdl = AutoModelForSequenceClassification.from_pretrained(nli_model)
        with torch.no_grad():
            inputs = tok(premise, hypothesis, truncation=True, padding=True, return_tensors="pt")
            logits = mdl(**inputs).logits
            probs = torch.softmax(logits, dim=-1)[0]
            # XNLI labels: 0=contradiction, 1=neutral, 2=entailment
            entailment_prob = float(probs[2].item())
            # Use configurable threshold
            from mas_legislative.config import RAGAS_NLI_THRESHOLD
            threshold = RAGAS_NLI_THRESHOLD
            return entailment_prob > threshold
    except Exception:
        # Conservative fallback: no entailment decision
        return False


def compute_ragas_metrics(report_text: str, gold_text: str, *, sample_size: int = None,
                          cos_tau: float = None, chrf_tau: float = None) -> Dict[str, Any]:
    """
    Compute RAGAS metrics with improved thresholds and fallbacks.
    
    Args:
        report_text: Generated report text
        gold_text: Reference gold text
        sample_size: Number of sentences to sample for NLI evaluation
        cos_tau: Cosine similarity threshold
        chrf_tau: chrF similarity threshold
    """
    # Use configurable defaults if not provided
    if sample_size is None:
        from mas_legislative.config import RAGAS_SAMPLE_SIZE
        sample_size = RAGAS_SAMPLE_SIZE
    if cos_tau is None:
        from mas_legislative.config import RAGAS_COSINE_THRESHOLD
        cos_tau = RAGAS_COSINE_THRESHOLD
    if chrf_tau is None:
        from mas_legislative.config import RAGAS_CHRF_THRESHOLD
        chrf_tau = RAGAS_CHRF_THRESHOLD
    
    print(f"Computing RAGAS metrics with thresholds: cos_tau={cos_tau}, chrf_tau={chrf_tau}, sample_size={sample_size}")
    
    # Sentence pools
    rep_s = _sentences(report_text)
    gold_s = _sentences(gold_text)
    
    if not rep_s or not gold_s:
        print("Warning: Empty sentence pools")
        return {"faithfulness": 0.0, "coverage": 0.0, "bertscore_f1": 0.0, "hallucination_rate": 1.0, "context_precision": None}

    print(f"Report sentences: {len(rep_s)}, Gold sentences: {len(gold_s)}")

    # Embeddings
    E_rep = _embed_sentences(rep_s)
    E_gold = _embed_sentences(gold_s)
    S = _cosine_matrix(E_rep, E_gold)
    
    print(f"Similarity matrix shape: {S.shape}")

    # Coverage: Anteil Report-Sätze mit Support
    covered = 0
    supports: List[Tuple[int, int, float, float]] = []  # (i, j, cos, chrf)
    for i in range(len(rep_s)):
        j = int(np.argmax(S[i])) if S.shape[1] else 0
        cosv = float(S[i, j]) if S.shape[1] else 0.0
        chv = _chrf(rep_s[i], gold_s[j]) if S.shape[1] else 0.0
        ok = (cosv >= cos_tau) or (chv >= chrf_tau)
        if ok:
            covered += 1
        supports.append((i, j, cosv, chv))
    
    coverage = covered / max(1, len(rep_s))
    print(f"Coverage: {covered}/{len(rep_s)} = {coverage:.4f}")

    # Faithfulness via NLI (sampled salient Sätze: nehmen Top-score Sätze bis sample_size)
    order = sorted(range(len(supports)), key=lambda k: max(supports[k][2], supports[k][3]), reverse=True)
    sample_idx = order[: min(sample_size, len(order))]
    
    entails = 0
    total_checked = 0
    for k in sample_idx:
        i, j, _, _ = supports[k]
        if _nli_entails(gold_s[j], rep_s[i]):
            entails += 1
        total_checked += 1
    
    faithfulness = entails / max(1, total_checked)
    print(f"Faithfulness: {entails}/{total_checked} = {faithfulness:.4f}")

    # Hallucination Rate
    hallucination_rate = 1.0 - faithfulness

    # BERTScore (Dokumentebene): paarweise matchen per argmax Zuordnung
    pairs_ref = []
    pairs_cand = []
    for i in range(len(rep_s)):
        j = int(np.argmax(S[i])) if S.shape[1] else 0
        pairs_ref.append(gold_s[j])
        pairs_cand.append(rep_s[i])
    
    bert_f1 = _bertscore(pairs_ref, pairs_cand)
    print(f"BERTScore F1: {bert_f1:.4f}")

    # Optional Context Precision: Anteil der als "hoch" markierten Matches
    high = sum(1 for _, _, c, h in supports if (c >= cos_tau and h >= chrf_tau))
    context_precision = (high / max(1, covered)) if covered else None

    result = {
        "faithfulness": round(float(faithfulness), 4),
        "coverage": round(float(coverage), 4),
        "bertscore_f1": round(float(bert_f1), 4),
        "hallucination_rate": round(float(hallucination_rate), 4),
        "context_precision": (None if context_precision is None else round(float(context_precision), 4)),
    }
    
    print(f"Final RAGAS metrics: {result}")
    return result


def append_ragas_to_csv(csv_path: str, meta: Dict[str, Any], scores: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    row = {
        "timestamp": meta.get("timestamp"),
        "pdf_path": meta.get("pdf_path"),
        "report_path": meta.get("report_path"),
        "gold_path": meta.get("gold_path"),
        "eval_mode": "RAGAS",
        "faithfulness": scores.get("faithfulness"),
        "coverage": scores.get("coverage"),
        "bertscore_f1": scores.get("bertscore_f1"),
        "hallucination_rate": scores.get("hallucination_rate"),
        "context_precision": scores.get("context_precision"),
    }
    write_header = not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def run_ragas_evaluation(pdf_path: str, report_path: str, gold_pdf_path: str, csv_path: str) -> Dict[str, Any]:
    from datetime import datetime
    
    print(f"Starting RAGAS evaluation: report={report_path}, gold={gold_pdf_path}")
    
    rep_text = ""
    try:
        with open(report_path, "r", encoding="utf-8") as fr:
            rep_text = fr.read()
            print(f"Report loaded: {len(rep_text)} chars")
    except Exception as e:
        print(f"Failed to read report as text: {e}")
        # If the report is a PDF, extract content
        try:
            rep_text = _load_pdf_text(report_path)
            print(f"Report extracted from PDF: {len(rep_text)} chars")
        except Exception as e2:
            print(f"Failed to extract report from PDF: {e2}")
            rep_text = ""
    
    gold_text = _load_pdf_text(gold_pdf_path)
    
    if not rep_text.strip():
        print("Error: Empty report text")
        return {"faithfulness": 0.0, "coverage": 0.0, "bertscore_f1": 0.0, "hallucination_rate": 1.0, "context_precision": None}
    
    if not gold_text.strip():
        print("Error: Empty gold text")
        return {"faithfulness": 0.0, "coverage": 0.0, "bertscore_f1": 0.0, "hallucination_rate": 1.0, "context_precision": None}
    
    # Use configurable thresholds for better results
    scores = compute_ragas_metrics(rep_text, gold_text)
    
    meta = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "pdf_path": pdf_path,
        "report_path": report_path,
        "gold_path": gold_pdf_path,
    }
    
    append_ragas_to_csv(csv_path, meta, scores)
    return scores



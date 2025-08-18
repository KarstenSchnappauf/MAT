from typing import List, Any, Dict

from .base import BaseAgent
from tools import eval_lcgs
from mas_legislative.utils.logger import logger
import re
from urllib.parse import urlparse


class EvalAgent(BaseAgent):
    """Agent wrapper for running LCGS evaluation and CSV logging with structured output."""

    def __init__(self):
        super().__init__()
        self.system_prompt = (
            "Du bist ein strukturierter LCGS‑Evaluationsagent. Gib AUSSCHLIESSLICH JSON zurück. "
            "Durchsuche das Scratchpad nach relevanten Informationen. Bis du einen Wert für die jeweilige Metrik berechnen kannst, "
            "Schema:{'LCGS': float|null, 'LCGS_raw': float|null, 'LCGS_note': str, "
            "'coverage': {'eligible_findings': int, 'total_findings': int, 'total_queries': int}, "
            "'bundle': {'score': float|null, 'decision': str, 'subs': dict}, "
            "'csv_row_written': bool}. "
            "Hinweise: Prüfe, ob Findings Pinpoints aus Qdrant‑Metadaten ('details.pinpoint'/'details.anchors') korrekt nutzen, "
            "ob Dual‑Evidence vorhanden ist und ob autoritative Links (gesetze‑im‑internet/EUR‑Lex/Curia/BVerfG) gesetzt wurden."
        )
        self.model_name = "eval-local"

    def run(self, *args, **kwargs) -> Dict[str, Any]:
        """No-op runner. Use run_content_only or run_from_two_sets."""
        return {"status": "noop", "structured": True}



    def run_from_two_sets(self, preds_findings: List[Any], gold_findings: List[Any], csv_path: str,
                           pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
        logger.log_agent_start("EVAL", "lcgs_two_sets", {
            "preds": len(preds_findings),
            "gold": len(gold_findings),
            "csv_path": csv_path,
            "pdf_path": pdf_path,
            "report_path": report_path,
            "gold_pdf_path": gold_pdf_path,
        })
        result = eval_lcgs.run_lcgs_evaluation_from_two_sets(
            preds_findings=preds_findings,
            gold_findings=gold_findings,
            csv_path=csv_path,
            pdf_path=pdf_path,
            report_path=report_path,
            gold_pdf_path=gold_pdf_path,
        )
        # Attach minimal structured envelope
        # Compute bundle score over predictions only (content-only part uses preds vs gold)
        try:
            from mas_legislative.tools.eval_lcgs import _compute_bundle_score
            bundle = _compute_bundle_score(preds_findings, result.get("LCGS"))
        except Exception:
            bundle = {"score": None, "decision": "n/a", "subs": {}}
        out = {
            "LCGS": result.get("LCGS"),
            "LCGS_raw": result.get("LCGS_raw"),
            "LCGS_note": result.get("LCGS_note", ""),
            "coverage": {
                "eligible_findings": result.get("submetrics", {}).get("eligible_findings", 0),
                "total_findings": result.get("submetrics", {}).get("total_findings", 0),
                "total_queries": result.get("submetrics", {}).get("total_queries", 0),
            },
            "bundle": bundle,
            "csv_row_written": True,
        }
        logger.log_agent_output("EVAL", "lcgs_two_sets", out)
        return out

    def run_content_only(self, preds_findings: List[Any], csv_path: str,
                          pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
        """Evaluate predictions against gold PDF content only (no gold agent run)."""
        logger.log_agent_start("EVAL", "lcgs_content_only", {
            "preds": len(preds_findings),
            "csv_path": csv_path,
            "pdf_path": pdf_path,
            "report_path": report_path,
            "gold_pdf_path": gold_pdf_path,
        })
        result = eval_lcgs.run_lcgs_evaluation_content_only(
            preds_findings=preds_findings,
            csv_path=csv_path,
            pdf_path=pdf_path,
            report_path=report_path,
            gold_pdf_path=gold_pdf_path,
        )
        diag = result.get("diagnostics", {})
        try:
            from mas_legislative.tools.eval_lcgs import _compute_bundle_score
            bundle = _compute_bundle_score(preds_findings, result.get("LCGS"))
        except Exception:
            bundle = {"score": None, "decision": "n/a", "subs": {}}
        out = {
            "LCGS": result.get("LCGS"),
            "LCGS_raw": result.get("LCGS_raw"),
            "LCGS_note": result.get("LCGS_note", ""),
            "coverage": {
                "eligible_findings": diag.get("eligible_findings", 0),
                "total_findings": diag.get("total_findings", 0),
                "total_queries": diag.get("total_queries", 0),
            },
            "bundle": bundle,
            "csv_row_written": True,
        }
        logger.log_agent_output("EVAL", "lcgs_content_only", out)
        return out

    # -----------------------------
    # Runtime rubric-based evaluator
    # -----------------------------
    def evaluate_finding_runtime(self, finding: Any, context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """Lightweight, deterministic evaluation of a single finding at runtime.

        Returns: {
          'score': float in [0,1],
          'decision': 'approve'|'retry_enforced'|'retry_deep'|'abstain',
          'reasons': [str],
          'checks': { ... granular booleans/scores ... }
        }
        """
        context = context or {}
        # normalize to dict
        if hasattr(finding, 'dict'):
            f = finding.dict()
        elif isinstance(finding, dict):
            f = dict(finding)
        else:
            f = {"issue": str(finding or ""), "confidence": 0.0, "citations": []}

        reasons: List[str] = []
        checks: Dict[str, Any] = {}

        # Schema checks
        schema_ok = True
        for key in ("issue", "confidence", "citations"):
            if key not in f:
                schema_ok = False
                reasons.append(f"missing_field:{key}")
        if not isinstance(f.get("citations", []), list):
            schema_ok = False
            reasons.append("citations_not_list")
        checks["schema_ok"] = schema_ok

        # Pinpoint patterns
        citations = [str(c) for c in (f.get("citations") or [])]
        pat_ecli = r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+"
        pat_rn = r"\b(Rn\.|Randnummer|para\.?)\s*\d{1,4}\b"
        pat_stat = r"(^|\b)(Art\.|§)\s*\d+[a-zA-Z]*.*(Abs\.|Satz|S\.)\s*\d+"
        has_pinpoint = any(re.search(pat_ecli, c) or (re.search(r"\bECLI:\w+", c) and re.search(pat_rn, c)) or re.search(pat_stat, c) for c in citations)
        checks["has_pinpoint"] = bool(has_pinpoint)
        if not has_pinpoint:
            reasons.append("missing_pinpoint")

        # Dual evidence (quote window + fuzzy)
        ev = (f.get("details") or {}).get("evidence_validation") if isinstance(f.get("details"), dict) else None
        dual_ok = bool(isinstance(ev, dict) and ev.get("passed"))
        checks["dual_evidence_ok"] = dual_ok
        if not dual_ok:
            reasons.append("dual_evidence_failed")

        # Canonical sources
        official = {"eur-lex.europa.eu", "curia.europa.eu", "www.gesetze-im-internet.de", "www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"}
        canon = []
        det = f.get("details") if isinstance(f.get("details"), dict) else {}
        if isinstance(det, dict):
            canon = det.get("canonical_sources") or []
        if not canon:
            canon = f.get("canonical_sources") or []
        def _domain(u: str) -> str:
            try:
                return urlparse(u).netloc.lower()
            except Exception:
                return ""
        has_official = any(_domain(x.get("canonical_uri", "")) in official for x in (canon or []) if isinstance(x, dict))
        checks["has_canonical_official"] = bool(has_official)
        if not has_official:
            reasons.append("no_official_canonical")

        # Case-law ECLI requirement
        case_like = any(re.search(r"\b(BVerfG|BGH|BVerwG|EuGH|Urteil|Beschluss|Az\.)\b", c, flags=re.IGNORECASE) for c in citations)
        has_ecli = any(re.search(pat_ecli, c) for c in citations)
        if case_like and not has_ecli:
            checks["case_law_without_ecli"] = True
            reasons.append("case_law_without_ecli")
        else:
            checks["case_law_without_ecli"] = False

        # Confidence factors
        conf = float(f.get("confidence", 0.0) or 0.0)
        cm = f.get("confidence_metrics") or {}
        factors = (cm.get("factors") if isinstance(cm, dict) else {}) or {}
        overall = float(cm.get("overall_confidence", conf) or conf)
        checks["overall_confidence"] = overall
        # Minimal factor thresholds (soft)
        min_factor_ok = (
            (factors.get("source_quality", 0.0) >= 0.55) and
            (factors.get("reasoning_consistency", 0.0) >= 0.55)
        )
        checks["min_factor_ok"] = min_factor_ok
        if not min_factor_ok:
            reasons.append("weak_factors")

        # Reflective extension: fact coverage, stance consistency, manipulation risk
        # Fact coverage: presence of citations + dual evidence + canonical
        fact_coverage = (
            (1.0 if checks.get("has_pinpoint") else 0.0) * 0.5 +
            (1.0 if checks.get("dual_evidence_ok") else 0.0) * 0.3 +
            (1.0 if checks.get("has_canonical_official") else 0.0) * 0.2
        )
        # Stance consistency: proxy via cross_agent_consensus if provided in context factors
        stance_consistency = float((context or {}).get("stance_consistency", 0.5))
        # Manipulation risk: prefer explicit manipulation_score in finding, else 0
        try:
            det = f.get("details", {}) if isinstance(f.get("details"), dict) else {}
            manipulation_score = float(f.get("manipulation_score", det.get("manipulation_score", 0.0)) or 0.0)
        except Exception:
            manipulation_score = 0.0

        # Compose score (bounded)
        parts = [
            0.25 * (1.0 if schema_ok else 0.0),
            0.25 * (1.0 if has_pinpoint else 0.0),
            0.20 * (1.0 if dual_ok else 0.0),
            0.15 * (1.0 if has_official else 0.0),
            0.15 * min(1.0, max(0.0, overall)),
        ]
        score = float(sum(parts))
        # Decision policy
        # Reflective abstain: if evidence weak and manipulation high
        reflective_abstain = (
            (not has_pinpoint or not dual_ok) and (manipulation_score >= 0.4)
        )
        if not schema_ok:
            decision = "abstain"
        elif reflective_abstain:
            decision = "reflect_and_abstain"
        elif score >= 0.75 and not checks["case_law_without_ecli"]:
            decision = "approve"
        elif score >= 0.5:
            decision = "retry_deep"
        else:
            decision = "retry_enforced"

        guidance = self._build_guidance(reasons, checks, f, context)
        out = {
            "score": round(score, 3),
            "decision": decision,
            "reasons": reasons,
            "checks": checks,
            "fact_coverage": round(float(fact_coverage), 3),
            "stance_consistency": round(float(stance_consistency), 3),
            "manipulation_risk": round(float(manipulation_score), 3),
            "guidance": guidance,
        }
        try:
            logger.log_agent_progress("EVAL", "runtime_judge", f"decision={decision} score={out['score']}")
            logger.log_agent_output("EVAL", "runtime_judge", out)
        except Exception:
            pass
        return out

    def _build_guidance(self, reasons: List[str], checks: Dict[str, Any], f: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Construct actionable guidance for the workflow based on evaluation checks."""
        guidance: Dict[str, Any] = {
            "require_pinpoint": False,
            "require_dual_evidence": False,
            "require_canonical": False,
            "require_ecli": False,
            "use_deep_research": False,
            "de_only": False,
            "collections_override": None,
            "top_k_override": None,
            "max_retries": 1,
            "seed_queries": [],
        }
        # Scope detection from custom prompt
        try:
            cp = str((context or {}).get("custom_prompt", "")).lower()
            if cp:
                guidance["de_only"] = (
                    any(k in cp for k in ["nur deutsche bundesgesetze", "nur deutsches bundesrecht", "nur deutsches recht", "ohne eu", "keine eu"]) or
                    ("bundesgesetze" in cp and not any(x in cp for x in [" eu", "richtlinie", "verordnung", "aeuv", "tfeu"]))
                )
        except Exception:
            guidance["de_only"] = False
        # Requirements
        if not checks.get("has_pinpoint"):
            guidance["require_pinpoint"] = True
            guidance["top_k_override"] = 20
            guidance["max_retries"] = 2
        if not checks.get("dual_evidence_ok"):
            guidance["require_dual_evidence"] = True
        if not checks.get("has_canonical_official"):
            guidance["require_canonical"] = True
        if checks.get("case_law_without_ecli"):
            guidance["require_ecli"] = True
        # Seed queries from anchors/citations
        try:
            det = f.get("details", {}) if isinstance(f.get("details"), dict) else {}
            anchors = det.get("anchors", []) if isinstance(det, dict) else []
            for a in anchors[:3]:
                guidance["seed_queries"].append(str(a))
            for c in (f.get("citations") or [])[:2]:
                guidance["seed_queries"].append(str(c))
        except Exception:
            pass
        # Collections override
        cols = (context or {}).get("collections", [])
        if guidance["de_only"] and cols:
            guidance["collections_override"] = [c for c in cols if c != "eu_law"] or ["bundesgesetze"]
        # Deep research when factors weak or canonical missing
        if (not checks.get("has_canonical_official")) or (not checks.get("dual_evidence_ok")):
            guidance["use_deep_research"] = True
        return guidance



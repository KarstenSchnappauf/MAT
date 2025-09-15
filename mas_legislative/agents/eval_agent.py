from typing import List, Any, Dict

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)

from .base import BaseAgent
from mas_legislative.tools import eval_lcgs
from mas_legislative.utils.logger import logger
import re
from urllib.parse import urlparse
from mas_legislative.config import SCORING_MODE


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
            "ob Dual‑Evidence vorhanden ist (EVIDENCE_SNIPPET mit [vorher/Ziel/nachher] oder ganzer Paragraph) und ob autoritative Links (gesetze‑im‑internet/EUR‑Lex/Curia/BVerfG) gesetzt wurden."
        )
        self.model_name = "eval-local"
    
    def create_evaluation_lcel_chain(self):
        """Create LCEL chain for enhanced evaluation with conditional assessment."""
        return (
            # Phase 1: Evaluation Context Analysis
            RunnablePassthrough.assign(
                finding_quality_indicators=lambda x: self._assess_finding_quality_indicators(x["finding"]),
                evidence_completeness=lambda x: self._assess_evidence_completeness(x["finding"]),
                rfi_compliance_status=lambda x: self._assess_rfi_compliance_status(x["finding"]),
                citation_quality=lambda x: self._assess_citation_quality(x["finding"])
            )
            # Phase 2: Conditional Evaluation Strategy
            | RunnableBranch(
                # Critical Issues - Detailed Analysis Path
                (lambda x: x["finding_quality_indicators"]["has_critical_issues"],
                 self._create_critical_evaluation_chain()),
                # Evidence Issues - Evidence-Focused Path
                (lambda x: not x["evidence_completeness"]["evidence_complete"],
                 self._create_evidence_focused_evaluation_chain()),
                # RFI Issues - RFI-Focused Path
                (lambda x: x["rfi_compliance_status"]["rfi_score"] < 0.7,
                 self._create_rfi_focused_evaluation_chain()),
                # Standard Evaluation Path
                self._create_standard_evaluation_chain()
            )
            # Phase 3: Parallel Evaluation Assessment
            | RunnableParallel({
                "runtime_evaluation": RunnablePassthrough(),
                "quality_metrics": self._create_quality_metrics_chain(),
                "compliance_check": self._create_compliance_check_chain(),
                "improvement_guidance": self._create_improvement_guidance_chain(),
                "confidence_calibration": self._create_confidence_calibration_chain()
            })
            # Phase 4: Evaluation Consensus Building
            | RunnableLambda(self._build_evaluation_consensus)
            # Phase 5: Final Evaluation Decision
            | RunnableLambda(self._make_final_evaluation_decision)
        )

    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the evaluation LCEL chain."""
        return self.create_evaluation_lcel_chain()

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
        try:
            # Emit reasoning snapshot if provided by evaluator
            reasoning = result.get("reasoning") or result.get("notes") or ""
            if isinstance(reasoning, str) and reasoning.strip():
                logger.log_agent_ai_message("EVAL", reasoning, kind="judge_reasoning", meta={"mode": "two_sets"})
        except Exception:
            pass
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
        # Optional: compute HdR audit score in parallel
        try:
            hdr = self._compute_hdr_audit(preds_findings)
            out.update(hdr)
        except Exception:
            pass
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
        try:
            reasoning = result.get("reasoning") or result.get("notes") or ""
            if isinstance(reasoning, str) and reasoning.strip():
                logger.log_agent_ai_message("EVAL", reasoning, kind="judge_reasoning", meta={"mode": "content_only"})
        except Exception:
            pass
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
        # Optional: compute HdR audit score in parallel
        try:
            hdr = self._compute_hdr_audit(preds_findings)
            out.update(hdr)
        except Exception:
            pass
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
        # Statutory pinpoint (Abs./Satz) and bracket-style like Art12(1) / §13(1) s2
        pat_stat = r"(^|\b)(Art\.|§)\s*\d+[a-zA-Z]*.*(Abs\.|Satz|S\.)\s*\d+"
        pat_stat_bracket = r"(^|\b)(Art\.?|§)\s*\d+[a-zA-Z]*\s*\(\d+[a-z]?\)(?:\s*(?:Satz|S\.|s)\s*\d+)?"
        has_pinpoint = any(
            re.search(pat_ecli, c)
            or (re.search(r"\bECLI:\w+", c) and re.search(pat_rn, c))
            or re.search(pat_stat, c)
            or re.search(pat_stat_bracket, c)
            for c in citations
        )
        checks["has_pinpoint"] = bool(has_pinpoint)
        if not has_pinpoint:
            reasons.append("missing_pinpoint")

        # Dual evidence (quote window + fuzzy)
        ev = (f.get("details") or {}).get("evidence_validation") if isinstance(f.get("details"), dict) else None
        dual_ok = bool(isinstance(ev, dict) and ev.get("passed"))
        # Fallbacks: consider LCEL validation and presence of norm/evidence snippets if early enrichment not done yet
        try:
            det0 = f.get("details", {}) if isinstance(f.get("details"), dict) else {}
            if not dual_ok and isinstance(det0, dict):
                lcel = det0.get("lcel_validation", {}) if isinstance(det0.get("lcel_validation"), dict) else {}
                dual_ok = bool(lcel.get("evidence_complete")) or bool(det0.get("norm_evidence") or det0.get("evidence_snippet"))
        except Exception:
            pass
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

        # Explanation presence (require detailed, traceable reasoning)
        det = f.get("details") if isinstance(f, dict) else {}
        def _len_ok(s: str) -> bool:
            try:
                return len((s or "").strip()) >= 80
            except Exception:
                return False
        explanation_present = False
        try:
            explanation_present = bool(
                (isinstance(f.get("explanation"), str) and _len_ok(f.get("explanation", ""))) or
                (isinstance(det, dict) and (
                    (isinstance(det.get("explanation"), str) and _len_ok(det.get("explanation", ""))) or
                    (isinstance(det.get("constitutional_analysis"), str) and _len_ok(det.get("constitutional_analysis", ""))) or
                    (isinstance(det.get("eu_law_analysis"), str) and _len_ok(det.get("eu_law_analysis", ""))) or
                    (isinstance(det.get("detailed_analysis"), str) and _len_ok(det.get("detailed_analysis", "")))
                ))
            )
        except Exception:
            explanation_present = False
        # Enforce ≥3 sentences (very light heuristic)
        def _sentences(s: str) -> int:
            try:
                import re
                parts = re.split(r"[\.!?]\s+", (s or "").strip())
                return len([p for p in parts if p])
            except Exception:
                return 0
        sent_ok = False
        if explanation_present:
            fields = [
                f.get("explanation", "") if isinstance(f, dict) else "",
                (det.get("explanation") if isinstance(det, dict) else "") if isinstance(det, dict) else "",
                (det.get("constitutional_analysis") if isinstance(det, dict) else "") if isinstance(det, dict) else "",
                (det.get("eu_law_analysis") if isinstance(det, dict) else "") if isinstance(det, dict) else "",
                (det.get("detailed_analysis") if isinstance(det, dict) else "") if isinstance(det, dict) else "",
            ]
            sent_ok = any(_sentences(x) >= 3 for x in fields if isinstance(x, str))
        checks["has_explanation"] = bool(explanation_present and sent_ok)
        if not explanation_present:
            reasons.append("missing_explanation")
        elif not sent_ok:
            reasons.append("explanation_too_short")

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
            "require_explanation": False,
            "require_ecli": False,
            "use_deep_research": False,
            "de_only": False,
            "collections_override": None,
            "top_k_override": None,
            "max_retries": 1,
            "seed_queries": [],
            # New structured retrieval plan, consumed by graph
            "retrieval_plan": {
                "queries": [],           # list[str]
                "collections": None,     # list[str] or None → use defaults/overrides
                "top_k": None,           # int or None
                "reranker_on": None,     # bool or None (leave as configured)
                "meta_filters_on": None  # bool or None
            },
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
        if not checks.get("has_explanation"):
            guidance["require_explanation"] = True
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

        # Optional pinpoint synthesis if citations empty but LAW_HINTS/anchors present
        try:
            cits_empty = not (f.get("citations") or [])
            det = f.get("details", {}) if isinstance(f.get("details"), dict) else {}
            anchors = det.get("anchors", []) if isinstance(det, dict) else []
            law_abbr = ""
            try:
                pl = det.get('parent_law') if isinstance(det, dict) else {}
                if isinstance(pl, dict):
                    law_abbr = str(pl.get('law_abbreviation', '')).strip()
            except Exception:
                law_abbr = ""
            if cits_empty and (anchors or law_abbr):
                seeds = []
                for a in anchors[:3]:
                    s = str(a)
                    if law_abbr and law_abbr not in s:
                        seeds.append(f"{law_abbr} {s}")
                    else:
                        seeds.append(s)
                # Heuristic: detect EU CELEX from custom prompt or anchors
                cp = str((context or {}).get("custom_prompt", ""))
                import re as _re
                m = _re.search(r"CELEX:([0-9A-Z]+)", cp + " " + " ".join([str(x) for x in anchors]), flags=_re.IGNORECASE)
                celex = m.group(1) if m else ""
                if celex and law_abbr:
                    seeds.append(f"CELEX:{celex} Art. Abs. {law_abbr}")
                guidance["seed_queries"].extend(seeds)
        except Exception:
            pass

        # Construct retrieval_plan from seed queries and overrides
        try:
            plan_q = list(dict.fromkeys([q for q in guidance["seed_queries"] if isinstance(q, str)]))[:4]
            guidance["retrieval_plan"]["queries"] = plan_q
            cols = guidance.get("collections_override") or (context or {}).get("collections") or None
            if cols:
                guidance["retrieval_plan"]["collections"] = cols
            if guidance.get("top_k_override"):
                guidance["retrieval_plan"]["top_k"] = int(guidance["top_k_override"])  # type: ignore
            # Toggle heuristics: if require_canonical or dual_evidence failed → keep reranker/meta_filters on
            guidance["retrieval_plan"]["reranker_on"] = True if (not checks.get("dual_evidence_ok") or not checks.get("has_canonical_official")) else None
            guidance["retrieval_plan"]["meta_filters_on"] = True if (checks.get("has_pinpoint") is False) else None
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

    # -----------------------------
    # HdR Audit scoring (Handbuch der Rechtsförmlichkeit)
    # -----------------------------
    def _compute_hdr_audit(self, preds_findings: List[Any]) -> Dict[str, Any]:
        """Compute HdR audit sub-metrics and aggregate score.

        HdR = 0.2*Hierarchy + 0.1*Scope + 0.15*Definitions + 0.15*Citation(full)
              + 0.1*Verweisung + 0.1*Art19 + 0.1*Clarity + 0.1*Transition
        """
        if not preds_findings:
            return {"hdr_score": 0.0, "hdr_sub": {}, "hdr_mode": SCORING_MODE}

        def _to_dict(x):
            return x.dict() if hasattr(x, "dict") else (x if isinstance(x, dict) else {})

        num = 0
        hier_ok = 0
        scope_hits = 0
        def_hits = 0
        full_hits = 0
        ref_score_sum = 0.0
        art19_ok_count = 0
        art19_total = 0
        clarity_sum = 0.0
        clarity_count = 0
        trans_hits = 0
        trans_total = 0

        for f in preds_findings:
            d = _to_dict(f)
            det = d.get("details", {}) or {}
            num += 1
            # Hierarchy consistency proxy: hierarchy label present OR applicable_principles present
            if d.get("hierarchy") or (d.get("collision_data", {}) or {}).get("applicable_principles"):
                hier_ok += 1
            # Scope
            if isinstance(det.get("scope_block"), dict) and det.get("scope_block"):
                scope_hits += 1
            # Definitions coverage
            defs = det.get("definitions") if isinstance(det, dict) else {}
            if isinstance(defs, dict) and defs:
                def_hits += 1
            # Full citation proxy: hdr_flags.full_citation_like or token heuristics in citations
            flags = det.get("hdr_flags", {}) if isinstance(det, dict) else {}
            full_like = bool(flags.get("full_citation_like"))
            if not full_like:
                cits = (d.get("citations") or []) + (det.get("citations") or [])
                full_like = any(any(k in str(c) for k in ["GG", "AEUV", "VO (EU)", "Richtlinie", "BGB", "StGB"]) for c in cits)
            if full_like:
                full_hits += 1
            # Reference technique: penalize dynamic rate; score = 1 - rate (clamped)
            reftech = det.get("reference_technique", {}) if isinstance(det, dict) else {}
            refs = reftech.get("refs", []) if isinstance(reftech, dict) else []
            if refs:
                total_refs = len(refs)
                dyn_refs = sum(1 for r in refs if isinstance(r, dict) and str(r.get("type", "")).lower()=="dynamic")
                rate = (dyn_refs / total_refs) if total_refs else 0.0
                ref_score_sum += max(0.0, min(1.0, 1.0 - float(rate)))
            else:
                ref_score_sum += 1.0  # no external refs → treat as neutral/ok
            # Art. 19 compliance (only when grundrechts_ingriff_map present)
            grmap = det.get("grundrechts_ingriff_map") if isinstance(det, dict) else None
            if isinstance(grmap, dict) and grmap:
                art19_total += 1
                if bool(det.get("art19_compliance")):
                    art19_ok_count += 1
            # Clarity
            cm = det.get("clarity_metrics") if isinstance(det, dict) else {}
            if isinstance(cm, dict) and (cm.get("clarity_score") is not None):
                try:
                    clarity_sum += float(cm.get("clarity_score") or 0.0)
                    clarity_count += 1
                except Exception:
                    pass
            # Transition rules
            tr = det.get("transition_rules") if isinstance(det, dict) else {}
            if isinstance(tr, dict):
                trans_total += 1
                if bool(tr.get("present")) and not bool(tr.get("retroactivity")):
                    trans_hits += 1

        # Averages
        n = max(1, num)
        hierarchy = hier_ok / n
        scope = scope_hits / n
        definitions = def_hits / n
        citation_full = full_hits / n
        verweisung = ref_score_sum / n
        art19 = (art19_ok_count / art19_total) if art19_total else 1.0
        clarity = (clarity_sum / clarity_count) if clarity_count else 0.7
        transition = (trans_hits / trans_total) if trans_total else 0.7

        hdr_score = (
            0.20 * hierarchy +
            0.10 * scope +
            0.15 * definitions +
            0.15 * citation_full +
            0.10 * verweisung +
            0.10 * art19 +
            0.10 * clarity +
            0.10 * transition
        )
        return {
            "hdr_mode": SCORING_MODE,
            "hdr_score": round(float(hdr_score), 4),
            "hdr_sub": {
                "hierarchy_consistency": round(float(hierarchy), 4),
                "scope_coverage": round(float(scope), 4),
                "definition_coverage": round(float(definitions), 4),
                "full_citation_ratio": round(float(citation_full), 4),
                "reference_technique_score": round(float(verweisung), 4),
                "art19_compliance": round(float(art19), 4),
                "clarity_score": round(float(clarity), 4),
                "transition_coverage": round(float(transition), 4),
            }
        }



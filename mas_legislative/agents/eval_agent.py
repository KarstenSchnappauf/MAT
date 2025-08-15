from typing import List, Any, Dict

from .base import BaseAgent
from tools import eval_lcgs


class EvalAgent(BaseAgent):
    """Agent wrapper for running LCGS evaluation and CSV logging with structured output."""

    def __init__(self):
        super().__init__()
        self.system_prompt = (
            "Du bist ein strukturierter LCGS‑Evaluationsagent. Gib AUSSCHLIESSLICH JSON zurück. "
            "Schema:{'LCGS': float|null, 'LCGS_raw': float|null, 'LCGS_note': str, "
            "'coverage': {'eligible_findings': int, 'total_findings': int, 'total_queries': int}, "
            "'csv_row_written': bool}"
            "Der LCGS-Wert ist der durchschnittliche LCGS-Wert der einzelnen Findings."
            "Der LCGS_raw-Wert ist der durchschnittliche LCGS-Wert der einzelnen Findings."
            "Der LCGS_note-Wert ist eine kurze Beschreibung des LCGS-Werts."
            "Der coverage-Wert ist ein Objekt mit den drei Submetriken eligible_findings, total_findings und total_queries."
            "Der csv_row_written-Wert ist ein boolescher Wert, der angibt, ob die Zeile in die CSV geschrieben wurde."
        )
        self.model_name = "eval-local"

    def run(self, *args, **kwargs) -> Dict[str, Any]:
        """No-op runner. Use run_content_only or run_from_two_sets."""
        return {"status": "noop", "structured": True}



    def run_from_two_sets(self, preds_findings: List[Any], gold_findings: List[Any], csv_path: str,
                           pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
        result = eval_lcgs.run_lcgs_evaluation_from_two_sets(
            preds_findings=preds_findings,
            gold_findings=gold_findings,
            csv_path=csv_path,
            pdf_path=pdf_path,
            report_path=report_path,
            gold_pdf_path=gold_pdf_path,
        )
        # Attach minimal structured envelope
        return {
            "LCGS": result.get("LCGS"),
            "LCGS_raw": result.get("LCGS_raw"),
            "LCGS_note": result.get("LCGS_note", ""),
            "coverage": {
                "eligible_findings": result.get("submetrics", {}).get("eligible_findings", 0),
                "total_findings": result.get("submetrics", {}).get("total_findings", 0),
                "total_queries": result.get("submetrics", {}).get("total_queries", 0),
            },
            "csv_row_written": True,
        }

    def run_content_only(self, preds_findings: List[Any], csv_path: str,
                          pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
        """Evaluate predictions against gold PDF content only (no gold agent run)."""
        result = eval_lcgs.run_lcgs_evaluation_content_only(
            preds_findings=preds_findings,
            csv_path=csv_path,
            pdf_path=pdf_path,
            report_path=report_path,
            gold_pdf_path=gold_pdf_path,
        )
        diag = result.get("diagnostics", {})
        return {
            "LCGS": result.get("LCGS"),
            "LCGS_raw": result.get("LCGS_raw"),
            "LCGS_note": result.get("LCGS_note", ""),
            "coverage": {
                "eligible_findings": diag.get("eligible_findings", 0),
                "total_findings": diag.get("total_findings", 0),
                "total_queries": diag.get("total_queries", 0),
            },
            "csv_row_written": True,
        }



from typing import List, Any, Dict

from .base import BaseAgent
from tools import eval_lcgs


class EvalAgent(BaseAgent):
    """Agent wrapper for running LCGS evaluation and CSV logging."""

    def __init__(self):
        super().__init__()
        self.system_prompt = "LCGS Evaluation Agent"
        self.model_name = "eval-local"

    def run(self, *args, **kwargs) -> Dict[str, Any]:
        """
        No-op run to satisfy BaseAgent abstract interface.
        Evaluation is performed via run_from_two_sets.
        """
        return {"status": "noop"}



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
        return result

    def run_content_only(self, preds_findings: List[Any], csv_path: str,
                          pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
        """Evaluate predictions against gold PDF content only (no gold agent run)."""
        return eval_lcgs.run_lcgs_evaluation_content_only(
            preds_findings=preds_findings,
            csv_path=csv_path,
            pdf_path=pdf_path,
            report_path=report_path,
            gold_pdf_path=gold_pdf_path,
        )



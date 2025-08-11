import argparse, os, sys
from dotenv import load_dotenv

# Ensure environment variables (including LangSmith tracing) are loaded before any other imports
load_dotenv(os.getenv("ENV_FILE", ".env"))

# Remove problematic paths and add current directory to Python path
sys.path = [p for p in sys.path if 'deer-flow' not in p]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.mas_graph_faiss import build_faiss_graph
from config import OUTPUT_REPORT, OUTPUT_DIR
from utils.logger import logger
from tools import md_to_pdf as mdpdf

def main():
    parser = argparse.ArgumentParser(description="Run Legislative MAS (PDF or prompt-only)")
    parser.add_argument("pdf_path", nargs="?", default=None, help="Path to draft bill PDF (optional if --prompt is provided)")
    parser.add_argument("-o", "--output", default=OUTPUT_REPORT, help="Output Markdown file (default: reports/report.md)")
    parser.add_argument("--prompt", type=str, default="", help="Custom analysis instructions for the AI system")
    parser.add_argument("--pdf", action="store_true", help="Also export a nicely formatted PDF next to the Markdown report")
    # Evaluation flags
    parser.add_argument("--eval", action="store_true", help="Run LCGS evaluation after analysis")

    parser.add_argument("--eval-pdf", type=str, default="", help="Path to a reference PDF to evaluate against (runs a second analysis and compares findings)")
    parser.add_argument("--eval-csv", type=str, default="/Users/karsten/MAT/reports/eval_results.csv", help="CSV path to append LCGS results")
    args = parser.parse_args()

    # Initialize workflow logging
    logger.log_workflow_start(args.pdf_path or "(prompt-only)", args.output)

    # Require at least a PDF or a prompt
    if not args.pdf_path and not args.prompt:
        logger.log_error("SYSTEM", ValueError("Either a PDF path or --prompt must be provided"), {
            "working_directory": os.getcwd()
        })
        print("Usage error: provide a PDF path or --prompt for prompt-only analysis")
        sys.exit(2)

    if args.pdf_path and not os.path.exists(args.pdf_path):
        logger.log_error("SYSTEM", FileNotFoundError(f"PDF not found: {args.pdf_path}"), {
            "pdf_path": args.pdf_path,
            "working_directory": os.getcwd()
        })
        print("PDF not found:", args.pdf_path)
        sys.exit(1)

    try:
        # Build workflow
        logger.log_agent_start("SYSTEM", "workflow_build", {
            "graph_type": "Enhanced FAISS-based LangGraph StateGraph",
            "agents_available": "All specialized legislative agents",
            "architecture": "FAISS vector store (eliminates chunk recursion)"
        })
        
        workflow = build_faiss_graph()
        
        logger.log_agent_output("SYSTEM", "workflow_build", {
            "workflow_built": True,
            "graph_compiled": True
        })
        
        # Run analysis
        logger.log_agent_start("WORKFLOW", "full_analysis", {
            "input_pdf": args.pdf_path,
            "output_target": args.output,
            "analysis_type": "Multi-agent legislative analysis with custom instructions" if args.prompt else "Multi-agent legislative analysis",
            "custom_prompt_provided": bool(args.prompt),
            "custom_prompt_preview": args.prompt[:100] + "..." if len(args.prompt) > 100 else args.prompt
        })
        
        # Prepare initial state supporting prompt-only
        initial_state = {}
        if args.pdf_path:
            initial_state["pdf_path"] = args.pdf_path
        if args.prompt:
            initial_state["custom_prompt"] = args.prompt
            logger.log_agent_progress("SYSTEM", "Custom prompt integration", 
                                    f"User instructions: {args.prompt[:150]}{'...' if len(args.prompt) > 150 else ''}")
        
        final_state = workflow.invoke(initial_state)

        # Ensure output directory exists
        out_dir = os.path.dirname(args.output) or OUTPUT_DIR
        if not os.path.isabs(args.output):
            # Place relative outputs into reports dir by default
            args.output = os.path.join(OUTPUT_DIR, args.output)
            out_dir = OUTPUT_DIR
        os.makedirs(out_dir, exist_ok=True)

        # Save report
        report_md = final_state.get("report_md", "# Kein Bericht erzeugt")
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report_md)
        
        # Optionally export PDF
        if args.pdf:
            try:
                pdf_path = mdpdf.md_to_pdf(args.output)
                logger.log_agent_progress("SYSTEM", "PDF export", f"Generated: {pdf_path}")
            except Exception as pdf_err:
                logger.log_error("SYSTEM", pdf_err, {"action": "md_to_pdf"})

        # Log successful completion
        total_findings = len(final_state.get("findings", []))
        logger.log_workflow_complete(total_findings, args.output)

        # Optional LCGS evaluation
        if args.eval:
            try:
                from agents.eval_agent import EvalAgent
                eval_agent = EvalAgent()

                if not args.eval_pdf:
                    raise ValueError("--eval requires --eval-pdf")
                
                # Run a second analysis to produce findings for the reference PDF
                logger.log_agent_start("EVAL", "reference_analysis", {
                    "reference_pdf": args.eval_pdf
                })
                # Globally disable web search during eval runs
                try:
                    from tools.tavily_search import set_web_search_enabled
                    set_web_search_enabled(False)
                except Exception:
                    pass
                ref_workflow = build_faiss_graph()
                ref_state = ref_workflow.invoke({
                    "pdf_path": args.eval_pdf,
                    "custom_prompt": args.prompt or "",
                    # run full chain (validate + report) for reference as well
                    "skip_report": False
                })
                # Prefer validated findings when available
                ref_findings = ref_state.get("validated_findings") or ref_state.get("findings", [])
                # Filter out error findings to avoid penalizing transient errors in eval
                def _not_error(f):
                    if hasattr(f, 'severity'):
                        return f.severity != 'error'
                    if isinstance(f, dict):
                        return f.get('severity') != 'error'
                    return True
                ref_findings = [f for f in ref_findings if _not_error(f)]

                # Use validated findings when present for preds, else fallback
                preds_findings = final_state.get("validated_findings") or final_state.get("findings", [])
                preds_findings = [f for f in preds_findings if _not_error(f)]

                lcgs_result = eval_agent.run_from_two_sets(
                    preds_findings=preds_findings,
                    gold_findings=ref_findings,
                    csv_path=args.eval_csv,
                    pdf_path=args.pdf_path or "",
                    report_path=args.output,
                    gold_pdf_path=args.eval_pdf,
                )

                logger.log_agent_output("EVAL", "lcgs", {"LCGS": lcgs_result.get("LCGS")})
                print(f"LCGS: {lcgs_result.get('LCGS')} (raw: {lcgs_result.get('LCGS_raw')})")
            except Exception as eval_err:
                logger.log_error("EVAL", eval_err, {
                    "action": "lcgs_evaluation",
                    "eval_pdf": args.eval_pdf,
                    "csv_path": args.eval_csv
                })
        
    except Exception as e:
        logger.log_error("SYSTEM", e, {
            "pdf_path": args.pdf_path,
            "output_path": args.output,
            "error_location": "main_workflow"
        })
        print(f"❌ Analysis failed: {str(e)}")
        raise

if __name__ == "__main__":
    main()

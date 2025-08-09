import argparse, os, sys

# Remove problematic paths and add current directory to Python path
sys.path = [p for p in sys.path if 'deer-flow' not in p]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.mas_graph_faiss import build_faiss_graph
from config import OUTPUT_REPORT
from utils.logger import logger

def main():
    parser = argparse.ArgumentParser(description="Run Legislative MAS (PDF or prompt-only)")
    parser.add_argument("pdf_path", nargs="?", default=None, help="Path to draft bill PDF (optional if --prompt is provided)")
    parser.add_argument("-o", "--output", default=OUTPUT_REPORT, help="Output Markdown file")
    parser.add_argument("--prompt", type=str, default="", help="Custom analysis instructions for the AI system")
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

        # Save report
        report_md = final_state.get("report_md", "# Kein Bericht erzeugt")
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report_md)
        
        # Log successful completion
        total_findings = len(final_state.get("findings", []))
        logger.log_workflow_complete(total_findings, args.output)
        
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

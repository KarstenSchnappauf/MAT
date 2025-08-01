import argparse, os, sys

# Remove problematic paths and add current directory to Python path
sys.path = [p for p in sys.path if 'deer-flow' not in p]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.mas_graph import build_graph
from config import OUTPUT_REPORT
from utils.logger import logger

def main():
    parser = argparse.ArgumentParser(description="Run Legislative MAS")
    parser.add_argument("pdf_path", help="Path to draft bill PDF")
    parser.add_argument("-o", "--output", default=OUTPUT_REPORT, help="Output Markdown file")
    args = parser.parse_args()

    # Initialize workflow logging
    logger.log_workflow_start(args.pdf_path, args.output)

    if not os.path.exists(args.pdf_path):
        logger.log_error("SYSTEM", FileNotFoundError(f"PDF not found: {args.pdf_path}"), {
            "pdf_path": args.pdf_path,
            "working_directory": os.getcwd()
        })
        print("PDF not found:", args.pdf_path)
        sys.exit(1)

    try:
        # Build workflow
        logger.log_agent_start("SYSTEM", "workflow_build", {
            "graph_type": "LangGraph StateGraph",
            "agents_available": "All specialized legislative agents"
        })
        
        workflow = build_graph()
        
        logger.log_agent_output("SYSTEM", "workflow_build", {
            "workflow_built": True,
            "graph_compiled": True
        })
        
        # Run analysis
        logger.log_agent_start("WORKFLOW", "full_analysis", {
            "input_pdf": args.pdf_path,
            "output_target": args.output,
            "analysis_type": "Multi-agent legislative analysis"
        })
        
        final_state = workflow.invoke({"pdf_path": args.pdf_path})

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

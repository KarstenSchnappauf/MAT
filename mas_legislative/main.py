import argparse, os, sys

# Remove problematic paths and add current directory to Python path
sys.path = [p for p in sys.path if 'deer-flow' not in p]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.mas_graph import build_graph
from config import OUTPUT_REPORT

def main():
    parser = argparse.ArgumentParser(description="Run Legislative MAS")
    parser.add_argument("pdf_path", help="Path to draft bill PDF")
    parser.add_argument("-o", "--output", default=OUTPUT_REPORT, help="Output Markdown file")
    args = parser.parse_args()

    if not os.path.exists(args.pdf_path):
        print("PDF not found:", args.pdf_path)
        sys.exit(1)

    workflow = build_graph()
    final_state = workflow.invoke({"pdf_path": args.pdf_path})

    report_md = final_state.get("report_md", "# Kein Bericht erzeugt")
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(report_md)
    print("✅ Bericht gespeichert:", args.output)

if __name__ == "__main__":
    main()

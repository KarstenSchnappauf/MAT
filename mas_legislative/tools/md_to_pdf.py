import os
import shutil
import subprocess
import tempfile
from typing import Optional


BASE_CSS = """
@page { size: A4; margin: 24mm 18mm; }
html { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen,
  Ubuntu, Cantarell, 'Helvetica Neue', Arial, 'Noto Sans', sans-serif;
  font-size: 12px; line-height: 1.55; color: #222; }
h1, h2, h3 { color: #0a2540; margin-top: 1.6em; }
h1 { font-size: 28px; border-bottom: 2px solid #e6e9ef; padding-bottom: 8px; }
h2 { font-size: 20px; border-left: 4px solid #0a2540; padding-left: 8px; }
h3 { font-size: 16px; }
p { margin: 0.6em 0; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace; }
pre { background: #f6f8fa; padding: 10px 12px; border-radius: 6px; overflow: auto; }
code { background: #f6f8fa; padding: 2px 4px; border-radius: 4px; }
table { width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 11px; }
th, td { border: 1px solid #e6e9ef; padding: 6px 8px; text-align: left; }
thead th { background: #f3f5f9; }
blockquote { border-left: 3px solid #0a2540; margin: 10px 0; padding: 4px 10px; color: #444; background: #fafbfc; }
hr { border: 0; border-top: 1px solid #e6e9ef; margin: 16px 0; }
.badge { display: inline-block; background: #0a2540; color: #fff; padding: 2px 6px; border-radius: 4px; font-size: 10px; }
"""


def md_to_pdf(md_path: str, pdf_path: Optional[str] = None, css: Optional[str] = None) -> str:
    """
    Convert a Markdown file to a styled PDF. Returns the generated PDF path.
    Primary engine: WeasyPrint (requires Cairo/Pango/GObject system libs).
    Fallback engine: pdfkit + wkhtmltopdf (requires wkhtmltopdf installed).
    """
    from markdown import markdown  # type: ignore

    if not os.path.exists(md_path):
        raise FileNotFoundError(f"Markdown file not found: {md_path}")

    if pdf_path is None:
        base, _ = os.path.splitext(md_path)
        pdf_path = base + ".pdf"

    # Ensure output dir exists
    out_dir = os.path.dirname(pdf_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    with open(md_path, "r", encoding="utf-8") as f:
        md_text = f.read()

    # Convert MD to HTML with some sane extensions for tables and code
    html_body = markdown(md_text, extensions=["extra", "codehilite", "tables", "sane_lists"])  # type: ignore
    html_doc = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Report</title>
</head>
<body>
{html_body}
</body>
</html>
"""

    style = css or BASE_CSS
    # Try WeasyPrint first
    try:
        from weasyprint import HTML, CSS  # type: ignore
        HTML(string=html_doc).write_pdf(pdf_path, stylesheets=[CSS(string=style)])
        return pdf_path
    except Exception as weasy_err:
        # Fallback to pdfkit if WeasyPrint not available or missing system deps
        try:
            import pdfkit  # type: ignore
            options = {
                'quiet': '',
                # Page settings roughly aligned with Weasy CSS
                'margin-top': '24mm',
                'margin-right': '18mm',
                'margin-bottom': '24mm',
                'margin-left': '18mm',
                'encoding': 'UTF-8',
            }
            # pdfkit cannot take external CSS easily; embed CSS inline is already done
            pdfkit.from_string(html_doc, pdf_path, options=options)
            return pdf_path
        except Exception as kit_err:
            # Final fallback: Chrome/Chromium headless if available
            chrome_candidates = [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Google Chrome Beta.app/Contents/MacOS/Google Chrome Beta",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                shutil.which("google-chrome"),
                shutil.which("chromium"),
                shutil.which("chromium-browser"),
            ]
            chrome_path = next((p for p in chrome_candidates if p and os.path.exists(p)), None)
            if chrome_path:
                with tempfile.TemporaryDirectory() as td:
                    html_file = os.path.join(td, "report.html")
                    with open(html_file, "w", encoding="utf-8") as hf:
                        hf.write(html_doc)
                    # Chrome headless print to PDF
                    try:
                        subprocess.run([
                            chrome_path,
                            "--headless=new",
                            f"--print-to-pdf={pdf_path}",
                            html_file
                        ], check=True)
                        return pdf_path
                    except Exception as chrome_err:
                        raise RuntimeError(
                            "PDF export failed. WeasyPrint error: " + str(weasy_err) +
                            "; pdfkit fallback error: " + str(kit_err) +
                            "; chrome fallback error: " + str(chrome_err) +
                            ". Install Chrome/Chromium or fix WeasyPrint system libs (brew install pango cairo gdk-pixbuf libffi glib)."
                        )
            # Raise a combined, helpful error
            raise RuntimeError(
                "PDF export failed. WeasyPrint error: " + str(weasy_err) +
                "; pdfkit fallback error: " + str(kit_err) +
                ". Install Chrome/Chromium for headless PDF or fix WeasyPrint system libs (brew install pango cairo gdk-pixbuf libffi glib)."
            )



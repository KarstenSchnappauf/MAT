import pdfplumber
from typing import List

def load_pdf(pdf_path:str) -> str:
    """Extracts text from PDF pages and joins with newline."""
    text_parts: List[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for p in pdf.pages:
            text_parts.append(p.extract_text() or "")
    return "\n".join(text_parts)

import pdfplumber
from typing import List
import os

def load_pdf(pdf_path: str) -> str:
    """Extracts text from PDF pages and joins with newline. Also supports .txt files for testing."""
    
    # Support text files for testing
    if pdf_path.endswith('.txt'):
        with open(pdf_path, 'r', encoding='utf-8') as f:
            return f.read()
    
    # Standard PDF loading
    text_parts: List[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for p in pdf.pages:
            text_parts.append(p.extract_text() or "")
    return "\n".join(text_parts)

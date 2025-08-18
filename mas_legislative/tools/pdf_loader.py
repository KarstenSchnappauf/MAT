import pdfplumber
from typing import List
import os
import re
from mas_legislative.utils.text_sanitizer import sanitize_pdf_text
import os
from mas_legislative.utils.logger import logger

def _extract_page_text_with_columns(page) -> str:
    """Attempt to reconstruct two-column text using word positions.

    Strategy: split words by page midline; sort by y0 then x0; rebuild lines.
    Falls back to page.extract_text() if words missing.
    """
    # Allow toggling of column reconstruction aggressiveness via env for A/B tests
    column_mode = os.getenv("PDF_COLUMN_MODE", "auto")  # "auto" | "simple" | "off"
    try:
        # Prefer structured words for robust column handling
        words = page.extract_words(use_text_flow=True, keep_blank_chars=False) or []
    except Exception:
        words = []
    if not words:
        try:
            return page.extract_text() or ""
        except Exception:
            return ""

    width = float(page.width or 0) if hasattr(page, "width") else 0.0
    mid_x = width / 2.0 if width else None

    left_words: List[dict] = []
    right_words: List[dict] = []
    if column_mode == "off":
        try:
            return page.extract_text() or ""
        except Exception:
            pass
    
    if mid_x and column_mode in ("auto", "simple"):
        for w in words:
            try:
                (left_words if float(w.get("x0", 0)) <= mid_x else right_words).append(w)
            except Exception:
                left_words.append(w)
    else:
        left_words = words

    def _rebuild(ws: List[dict]) -> str:
        # group by approximate lines using y0 buckets
        ws_sorted = sorted(ws, key=lambda w: (round(float(w.get("top", w.get("y0", 0)))/2.0, 1), float(w.get("x0", 0))))
        lines: List[List[str]] = []
        last_y = None
        buf: List[str] = []
        for w in ws_sorted:
            y = round(float(w.get("top", w.get("y0", 0)))/2.0, 1)
            text = w.get("text", "")
            if last_y is None:
                buf = [text]
                last_y = y
                continue
            if abs(y - last_y) <= 0.1:
                buf.append(text)
            else:
                lines.append(buf)
                buf = [text]
                last_y = y
        if buf:
            lines.append(buf)
        return "\n".join(" ".join(line) for line in lines)

    left_text = _rebuild(left_words) if left_words else ""
    right_text = _rebuild(right_words) if right_words else ""
    # Return left column then right column to preserve typical reading order
    combined = (left_text + ("\n" if left_text and right_text else "") + right_text).strip()
    # If simple mode produced an imbalanced result (e.g., all text in one column), fallback
    if column_mode == "auto":
        if (not left_text and right_text) or (not right_text and left_text):
            try:
                fallback = page.extract_text() or combined
                return fallback.strip()
            except Exception:
                return combined
    return combined


def _needs_ocr(text: str) -> bool:
    # Heuristic: very short or empty page text → attempt OCR
    if not text:
        return True
    # If after sanitizing, less than 40 chars, consider OCR
    return len(text.strip()) < 40


def _ocr_page(pdf_path: str, page_number_one_based: int) -> str:
    """OCR a single PDF page if pytesseract/pdf2image are available.

    Returns empty string on failure.
    """
    try:
        from pdf2image import convert_from_path  # type: ignore
        import pytesseract  # type: ignore
    except Exception as e:
        logger.log_agent_progress("SYSTEM", "OCR unavailable", f"{type(e).__name__}: {e}")
        return ""
    try:
        images = convert_from_path(pdf_path, dpi=300, first_page=page_number_one_based, last_page=page_number_one_based)
        if not images:
            return ""
        text = pytesseract.image_to_string(images[0], lang="deu+eng")
        return text or ""
    except Exception as e:
        logger.log_error("SYSTEM", e, {"action": "ocr_page", "page": page_number_one_based})
        return ""


def load_pdf(pdf_path: str) -> str:
    """Extract text from PDF pages with column handling and OCR fallback.

    Also supports .txt and .md files. Inserts explicit page markers to enable
    downstream page-id mapping: a line with __PAGE_{i}__ between pages.
    """
    # Support plain text and Markdown files as sources (auto-detected by extension)
    if pdf_path.endswith('.txt') or pdf_path.endswith('.md') or pdf_path.endswith('.markdown'):
        try:
            with open(pdf_path, 'r', encoding='utf-8') as f:
                raw = f.read()
        except Exception as e:
            logger.log_error("SYSTEM", e, {"action": "read_text_like_file", "path": pdf_path})
            return ""
        # If Markdown, strip common syntax to plain text for robust retrieval
        if pdf_path.endswith('.md') or pdf_path.endswith('.markdown'):
            raw = _markdown_to_text(raw)
        return sanitize_pdf_text(raw)

    text_parts: List[str] = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for idx, p in enumerate(pdf.pages, start=1):
                try:
                    page_text_raw = _extract_page_text_with_columns(p)
                except Exception:
                    page_text_raw = p.extract_text() or ""
                page_text = sanitize_pdf_text(page_text_raw or "")
                if _needs_ocr(page_text):
                    ocr_text = _ocr_page(pdf_path, idx)
                    if ocr_text:
                        page_text = sanitize_pdf_text(ocr_text)
                text_parts.append(page_text)
                # Insert explicit page marker after each page (except last; harmless if present)
                text_parts.append(f"__PAGE_{idx}__")
    except Exception as e:
        logger.log_error("SYSTEM", e, {"action": "pdf_load", "pdf_path": pdf_path})
        # Fallback: empty text
        return ""

    raw = "\n".join(text_parts)
    # Final sanitize (idempotent)
    return sanitize_pdf_text(raw)


def _markdown_to_text(md: str) -> str:
    """Lightweight Markdown → plain text conversion for evaluation inputs.

    Preserves headings and link text; removes code fences and most markup.
    """
    try:
        text = md
        # Remove code fences and inline code markers
        text = re.sub(r"```[\s\S]*?```", "\n", text)
        text = re.sub(r"`([^`]+)`", r"\1", text)
        # Images: ![alt](url) → alt
        text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
        # Links: [label](url) → label
        text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", text)
        # Strip heading markers
        text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
        # Tables: drop pipes and delimiter rows
        text = re.sub(r"^\s*\|", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*[-:]{3,}\s*(\|\s*[-:]{3,}\s*)+$", "", text, flags=re.MULTILINE)
        # HTML tags (basic)
        text = re.sub(r"<[^>]+>", " ", text)
        # Collapse multiple spaces/newlines
        text = re.sub(r"\r", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        return text.strip()
    except Exception:
        return md

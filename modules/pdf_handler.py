"""PDF and Word (.docx) text extraction. Files are parsed as data; nothing is ever executed."""
from __future__ import annotations

import html
import io
import re
import zipfile

MAX_PAGES = 80
MAX_CHARS = 150_000
MAX_XML_BYTES = 30 * 1024 * 1024


def _fitz():
    try:
        import pymupdf as fitz  # newer PyMuPDF
    except ImportError:
        import fitz  # type: ignore
    return fitz


def extract_pdf(data: bytes, max_pages: int = MAX_PAGES, max_chars: int = MAX_CHARS) -> dict:
    result = {"text": "", "title": "", "author": "", "pages": 0, "pages_read": 0, "limitations": []}
    try:
        fitz = _fitz()
    except ImportError:
        result["limitations"].append("PDF support is not installed on this server (PyMuPDF is missing).")
        return result
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        result["limitations"].append("The PDF file is damaged or could not be opened.")
        return result
    try:
        if doc.needs_pass:
            result["limitations"].append("The PDF is password-protected, so its text cannot be read.")
            return result
        meta = doc.metadata or {}
        result["title"] = (meta.get("title") or "").strip()
        result["author"] = (meta.get("author") or "").strip()
        total = doc.page_count
        result["pages"] = total
        parts, chars, read = [], 0, 0
        for i in range(min(total, max_pages)):
            try:
                text = doc.load_page(i).get_text("text").strip()
            except Exception:
                continue
            read += 1
            if text:
                parts.append(f"[Page {i + 1}]\n{text}")
                chars += len(text)
            if chars >= max_chars:
                break
        result["pages_read"] = read
        result["text"] = "\n\n".join(parts)[:max_chars]
        if read < total:
            result["limitations"].append(f"Only the first {read} of {total} pages were read.")
        if len(result["text"]) < 100 * max(read, 1) and len(result["text"]) < 400:
            result["limitations"].append(
                "The PDF contains little or no selectable text. It may be a scanned document; OCR is not supported.")
    finally:
        doc.close()
    return result


def extract_docx(data: bytes, max_chars: int = MAX_CHARS) -> dict:
    """Minimal .docx reader (regex over word/document.xml; no XML parser, no macros)."""
    result = {"text": "", "title": "", "limitations": []}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > MAX_XML_BYTES:
                result["limitations"].append("The Word document is too large to read safely.")
                return result
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
    except (zipfile.BadZipFile, KeyError):
        raise ValueError("not a docx file")
    paragraphs = []
    for chunk in xml.split("</w:p>"):
        chunk = chunk.replace("<w:tab/>", "\t").replace("<w:br/>", "\n")
        runs = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>|(\t)|(\n)", chunk, flags=re.S)
        line = "".join(r[0] or r[1] or r[2] for r in runs)
        line = html.unescape(line).strip()
        if line:
            paragraphs.append(line)
    result["text"] = "\n".join(paragraphs)[:max_chars]
    if not result["text"]:
        result["limitations"].append("No readable text was found in the Word document.")
    return result

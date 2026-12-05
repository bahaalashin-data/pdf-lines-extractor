"""
Customs.py - minimal PDF text extraction helper for pdf-lines-extractor.

This is a small, self-contained reference implementation of the interface that
core.py expects. It uses PyMuPDF (imported as ``fitz``) to open a PDF from a
URL or a local path and returns its text, page by page, line by line.

Install the dependency:
    pip install pymupdf
"""

import urllib.request
from urllib.parse import urlparse

try:
    import pymupdf as fitz  # current PyMuPDF import name
except ImportError:  # older PyMuPDF versions
    import fitz

_DOWNLOAD_TIMEOUT = 30  # seconds; the caller (core.py) enforces its own per-file timeout
_USER_AGENT = "Mozilla/5.0 (compatible; pdf-lines-extractor)"


def _open_pdf(source: str):
    """Open a PDF from an http(s) URL or from a local file path."""
    if urlparse(source).scheme in ("http", "https"):
        request = urllib.request.Request(source, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(request, timeout=_DOWNLOAD_TIMEOUT) as response:
            data = response.read()
        return fitz.open(stream=data, filetype="pdf")
    return fitz.open(source)


def Fitz_Parse_Safe(urls: list, how: str = "line") -> dict:
    """
    Takes a list containing a single PDF URL (or local path), opens it, and
    returns a dict: { url: [ [line1, line2, ...], [line1, ...], ... ] }
    where the outer list is pages and the inner list is lines on that page.

    how="line" (default) -> each page is a list of non-empty text lines.
    how="page"           -> each page is a list holding one string (the page text).

    Returns an empty dict on any failure (bad URL, not a PDF, network error,
    encrypted file, ...), so the caller can mark the file as failed and move on.
    """
    if not urls:
        return {}

    url = urls[0]
    try:
        with _open_pdf(url) as doc:
            if doc.needs_pass:
                return {}
            pages = []
            for page in doc:
                text = page.get_text("text")
                if how == "page":
                    pages.append([text.strip()])
                else:
                    pages.append([ln.strip() for ln in text.splitlines() if ln.strip()])
        return {url: pages}
    except Exception:
        return {}


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python Customs.py <pdf_url_or_path>")
        raise SystemExit(1)

    result = Fitz_Parse_Safe([sys.argv[1]])
    for u, pdf_pages in result.items():
        print(f"{u}: {len(pdf_pages)} pages")
        for number, lines in enumerate(pdf_pages, start=1):
            print(f"--- page {number} ({len(lines)} lines)")
            for line in lines[:5]:
                print("   ", line)
    if not result:
        print("Failed to parse the PDF.")
"""PDF source helpers shared by the extraction core."""

import urllib.request
from pathlib import Path
from urllib.parse import urlparse

try:
    import pymupdf as fitz
except ImportError:
    import fitz

_DOWNLOAD_TIMEOUT = 30
_USER_AGENT = "Mozilla/5.0 (compatible; pdf-lines-extractor)"


def Get_local_pdf(source: str) -> bytes:
    """Read a PDF from a local path."""
    return Path(source).read_bytes()


def Get_URL_PDF(url: str) -> bytes:
    """Download a PDF from an HTTP(S) URL."""
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=_DOWNLOAD_TIMEOUT) as response:
        return response.read()


def _open_pdf(source: str):
    """Open a PDF from an HTTP(S) URL or local path."""
    if urlparse(source).scheme in ("http", "https"):
        return fitz.open(stream=Get_URL_PDF(source), filetype="pdf")
    return fitz.open(source)


def Fitz_Parse_Safe(urls: list, how: str = "line") -> dict:
    """
    Return extracted pages keyed by the source.

    With ``how="line"``, each page is a list of non-empty text lines.
    With ``how="page"``, each page is a one-element list containing its text.
    """
    if not urls:
        return {}

    source = urls[0]
    try:
        with _open_pdf(source) as document:
            if document.needs_pass:
                return {}
            pages = []
            for page in document:
                text = page.get_text("text")
                if how == "page":
                    pages.append([text.strip()])
                else:
                    pages.append([line.strip() for line in text.splitlines() if line.strip()])
        return {source: pages}
    except Exception:
        return {}


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python Customs.py <pdf_url_or_path>")
        raise SystemExit(1)

    result = Fitz_Parse_Safe([sys.argv[1]])
    for source, pdf_pages in result.items():
        print(f"{source}: {len(pdf_pages)} pages")
        for number, lines in enumerate(pdf_pages, start=1):
            print(f"--- page {number} ({len(lines)} lines)")
            for line in lines[:5]:
                print("   ", line)
    if not result:
        print("Failed to parse the PDF.")
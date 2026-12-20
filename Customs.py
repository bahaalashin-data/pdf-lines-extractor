"""PDF source helpers shared by the extraction core."""

import urllib.request
from pathlib import Path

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

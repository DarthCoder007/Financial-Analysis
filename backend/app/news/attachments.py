"""PDF attachments of KAP disclosures: finding the link and reading the first pages. Pure functions
(no I/O); the download is in app/news/collectors/kap.py.

Attachments are third-party files: nothing in here raises for a broken, encrypted or scanned one.
"""

import io
import logging
import re
import struct

from pypdf import PdfReader

from app.news.normalize import fold, strip_html

BASE = "https://www.kap.org.tr"
ATTACHMENT_URL = re.compile(r"https://www\.kap\.org\.tr/tr/api/file/download/[0-9a-f]{32}")
_LINK = re.compile(
    r'<a\b[^>]*\bhref="((?:https://www\.kap\.org\.tr)?/tr/api/file/download/[0-9a-f]{32})"'
    r"[^>]*>(.{0,600}?)</a>",
    re.S,
)
_ENGLISH = frozenset({"en", "eng", "english", "ing", "ingilizce"})
# KAP sends the file as a serialized Java byte[]: 23 bytes, the length (4 bytes) and the content.
_JAVA_ARRAY = b"\xac\xed\x00\x05"
_JAVA_HEADER = 23
_PDF = b"%PDF-"
_LEADING_JUNK = 1024  # the PDF header may follow some other bytes

MAX_TEXT = 5000  # characters
MIN_TEXT = 200  # fewer letters and digits: a scan or an image with a verification code

# pypdf reports every flaw of a file as a warning.
logging.getLogger("pypdf").setLevel(logging.ERROR)


def attachment_link(html: str) -> str | None:
    """The first PDF attached to a disclosure page, preferring one not marked as English."""
    found: list[tuple[bool, str]] = []
    for href, label in _LINK.findall(html):
        name = strip_html(label)
        if not name.lower().endswith(".pdf"):
            continue
        url = href if href.startswith("https://") else BASE + href
        found.append((bool(_ENGLISH & set(fold(name).split())), url))
    return min(found, key=lambda f: f[0])[1] if found else None


def pdf_bytes(content: bytes) -> bytes | None:
    """The PDF inside a download, None when it holds something else or is incomplete."""
    if content.startswith(_JAVA_ARRAY):
        head = _JAVA_HEADER + 4
        if len(content) < head:
            return None
        (length,) = struct.unpack(">I", content[_JAVA_HEADER:head])
        content = content[head : head + length]
        if len(content) != length:
            return None
    start = content.find(_PDF, 0, _LEADING_JUNK)
    return content[start:] if start >= 0 else None


def pdf_text(content: bytes, *, max_pages: int) -> str | None:
    """Text of the first pages, None for a scanned, encrypted or broken file."""
    data = pdf_bytes(content)
    if data is None:
        return None
    lines: list[str] = []
    length = 0
    try:
        reader = PdfReader(io.BytesIO(data))
        for i in range(min(max_pages, len(reader.pages))):
            for raw in reader.pages[i].extract_text().splitlines():
                line = " ".join(raw.split())
                if line and line not in lines[-1:]:
                    lines.append(line)
                    length += len(line) + 1
            if length > MAX_TEXT:
                break
    except Exception:  # pypdf raises many types (also KeyError, RecursionError) for broken files
        return None
    text = "\n".join(lines)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT].rsplit("\n", 1)[0]
    return text if _readable(text) else None


def _readable(text: str) -> bool:
    """Enough letters and digits, mostly: fonts without a character map give symbols."""
    visible = [c for c in text if not c.isspace()]
    words = sum(c.isalnum() for c in visible)
    return words >= MIN_TEXT and words >= 0.6 * len(visible)

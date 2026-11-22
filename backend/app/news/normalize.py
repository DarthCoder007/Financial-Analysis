"""Text/URL normalization used for dedup and symbol matching. Pure functions."""

import hashlib
import html
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|cmpid|ncid|yptr|guccounter|.*_source)$",
    re.IGNORECASE,
)
_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"[a-z0-9]+")
SUMMARY_MAX_CHARS = 600
FUTURE_TOLERANCE = timedelta(minutes=10)


def canonical_url(url: str) -> str:
    """https, lowercase host, no fragment, no tracking params, sorted query, no trailing slash."""
    parts = urlsplit(url.strip())
    scheme = "https" if parts.scheme in ("http", "https", "") else parts.scheme.lower()
    host = parts.netloc.lower()
    query = urlencode(
        sorted(
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not _TRACKING_PARAMS.match(k)
        )
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((scheme, host, path, query, ""))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tr_lower(text: str) -> str:
    """Turkish-aware lowercasing (I -> ı, İ -> i) before generic lower()."""
    return text.replace("I", "ı").replace("İ", "i").lower()


def fold(text: str) -> str:
    """Lowercase, strip diacritics (ş->s, ı->i, ü->u ...), keep [a-z0-9] tokens separated by spaces.

    Used for title hashing and alias matching so 'Türk Hava Yolları'nın' and
    'TURK HAVA YOLLARI' compare equal token-wise.
    """
    lowered = tr_lower(text).replace("ı", "i")
    decomposed = unicodedata.normalize("NFKD", lowered)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(_TOKEN.findall(ascii_only))


def tokens(text: str) -> list[str]:
    return fold(text).split()


def title_hash(title: str) -> str:
    return sha256(fold(title))


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    return _WS.sub(" ", html.unescape(" ".join(parser.parts))).strip()


def clean_summary(value: str | None, *, title: str | None = None) -> str | None:
    text = strip_html(value)
    if not text or (title and fold(text) == fold(title)):
        return None
    if len(text) > SUMMARY_MAX_CHARS:
        cut = text[:SUMMARY_MAX_CHARS].rsplit(" ", 1)[0]
        text = cut.rstrip(" ,.;:") + "…"
    return text


def clamp_published(published: datetime | None, fetched_at: datetime) -> datetime:
    """Missing or implausibly future timestamps fall back to the fetch time (UTC)."""
    if published is None:
        return fetched_at
    published = published.astimezone(UTC)
    return fetched_at if published > fetched_at + FUTURE_TOLERANCE else published

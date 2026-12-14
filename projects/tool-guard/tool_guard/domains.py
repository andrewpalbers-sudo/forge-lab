"""Host extraction and allowlist matching shared by the scanner and the plan check."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_EMAIL = re.compile(r"^[^@\s]+@([^@\s]+)$")
_DOMAIN = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$")
# Backslashes, spaces and control characters make parsers disagree on the host
# ("http://evil.test\\@example.com" goes to evil.test in a browser), so such a destination names no host.
_AMBIGUOUS = re.compile(r"[\\\s\x00-\x1f\x7f]")
# Without a scheme, a path, query, fragment or port ("evil.test/@example.com") hides the real host.
_SCHEMELESS_UNREADABLE = re.compile(r"[/?#:]")


def normalize_domain(value: str) -> str:
    """Lowercase a bare domain for an allowlist; reject anything with a scheme, path or port."""
    d = value.strip().lower().rstrip(".")
    if not _DOMAIN.match(d):
        raise ValueError(f"not a bare domain: {value!r}")
    return d


def host_of(destination: str) -> str | None:
    """The host a URL, email address or bare domain points at, or None when there is none."""
    text = destination.strip().lower()
    if not text or _AMBIGUOUS.search(text):
        return None
    if text.startswith("www."):
        text = "http://" + text
    if "://" in text:
        try:
            host = urlsplit(text).hostname
        except ValueError:
            return None
        return host.rstrip(".") if host else None
    if _SCHEMELESS_UNREADABLE.search(text):
        return None
    m = _EMAIL.match(text)
    if m:
        text = m.group(1)
    text = text.rstrip(".")
    return text if _DOMAIN.match(text) else None


def host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    """True when host is an allowlisted domain or a subdomain of one (never a look-alike suffix)."""
    h = host.lower().rstrip(".")
    return any(h == d or h.endswith("." + d) for d in allowed)

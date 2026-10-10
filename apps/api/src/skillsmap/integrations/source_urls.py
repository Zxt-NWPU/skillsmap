"""Normalize external search IRIs to contract-safe HTTP URIs without fetching."""
import ipaddress
import re
import unicodedata
from urllib.parse import quote, urlsplit, urlunsplit

from jsonschema import FormatChecker

_FORMATS = FormatChecker()


def normalize_source_url(value):
    """Keep query order/valid escapes; reject credentials, local hosts and controls."""
    if not isinstance(value, str) or len(value) > 2000:
        return None
    if not re.match(r"^https?://", value, re.IGNORECASE):
        return None
    # urlsplit silently removes some controls. Reject them before parsing.
    if "\\" in value or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value):
        return None
    try:
        parts = urlsplit(value)
        if not parts.hostname or parts.username is not None or parts.password is not None:
            return None
        host = parts.hostname.encode("idna").decode("ascii").lower()
        checked_host = host.rstrip(".")
        if checked_host == "localhost" or checked_host.endswith((".localhost", ".local")):
            return None
        try:
            address = ipaddress.ip_address(checked_host)
        except ValueError:
            if len(host) > 253 or not re.fullmatch(r"[a-z0-9.-]+", host):
                return None
            if any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
                   for label in checked_host.split(".")):
                return None
        else:
            if not address.is_global:
                return None
            if address.version == 6:
                host = "[" + host + "]"
        # Preserve explicit ports and validate their range, including malformed ports.
        port = parts.port
        netloc = host + (":" + str(port) if port is not None else "")

        def encoded(component, safe):
            component = re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", component)
            return quote(component, safe=safe + "%", encoding="utf-8", errors="strict")

        url = urlunsplit((parts.scheme.lower(), netloc,
                         encoded(parts.path, "/:@!$&'()*+,;=-._~"),
                         encoded(parts.query, "/?:@!$&'()*+,;=-._~"),
                         encoded(parts.fragment, "/?:@!$&'()*+,;=-._~")))
        return url if len(url) <= 2000 and _FORMATS.conforms(url, "uri") else None
    except (ValueError, UnicodeError):
        return None

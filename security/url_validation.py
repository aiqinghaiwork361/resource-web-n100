"""URL validation helpers for security-sensitive outbound requests."""
import ipaddress
import socket
from urllib.parse import urlsplit

IMG_PROXY_ALLOWED_HOSTS = ("tmdb.org", "doubanio.com")


def img_proxy_url_ok(url):
    """Validate an image proxy URL and reject SSRF/private-network targets.

    Returns (ok, reason). Redirects must also be disabled by the caller:
    validating the initial host does not validate a redirect destination.
    """
    raw = (url or "").strip()
    if not raw:
        return False, "empty"
    try:
        parts = urlsplit(raw)
    except ValueError:
        return False, "unparsable"
    if parts.scheme != "https":
        return False, "scheme"
    if parts.username or parts.password:
        return False, "userinfo"
    try:
        host = (parts.hostname or "").lower()
        port = parts.port or 443
    except ValueError:
        return False, "unparsable"
    if not host:
        return False, "no-host"
    if not any(host == domain or host.endswith("." + domain)
               for domain in IMG_PROXY_ALLOWED_HOSTS):
        return False, "host"
    try:
        infos = socket.getaddrinfo(
            host, port, proto=socket.IPPROTO_TCP
        )
    except OSError:
        return False, "dns"
    if not infos:
        return False, "dns"
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except (ValueError, IndexError, TypeError):
            return False, "bad-ip"
        if (address.is_private or address.is_loopback or address.is_link_local
                or address.is_reserved or address.is_multicast
                or address.is_unspecified):
            return False, "private-ip"
    return True, ""

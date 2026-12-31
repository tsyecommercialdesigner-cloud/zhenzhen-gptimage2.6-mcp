from ipaddress import ip_address
from urllib.parse import urlsplit

from ..domain.models import Invalid


def public_link(url: str) -> str:
    """Reject non-public literals and known share pages. Never fetch the URL."""
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower().rstrip(".")
        _ = u.port
        if (
            u.scheme not in ("http", "https")
            or not host
            or u.port == 0
            or "%" in host
            or any(ord(c) < 32 or ord(c) == 127 for c in url)
            or u.username is not None
            or u.fragment
            or "\\" in url
            or any(c.isspace() for c in url)
        ):
            raise ValueError
        try:
            address = ip_address(host)
        except ValueError:
            if (
                "." not in host
                or host.endswith((".localhost", ".local", ".internal"))
                or host in ("pan.baidu.com", "drive.google.com", "www.alipan.com")
                or host.replace(".", "").isdigit()
            ):
                raise ValueError from None
        else:
            if not address.is_global or address.is_multicast:
                raise ValueError
    except ValueError:
        raise Invalid("url") from None
    return url

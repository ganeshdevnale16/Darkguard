"""Target validation for everything the scanner (and verification checks) fetch.

Blocks non-HTTP schemes, private/loopback/link-local/metadata addresses
(checked on every request after DNS resolution, so DNS rebinding and
redirects cannot bypass it), and hosts outside the asset's allow-list.
"""
import ipaddress
import socket
from urllib.parse import urlsplit

from app.core.config import get_settings


class BlockedTarget(Exception):
    pass


def _ip_blocked(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved
            or addr.is_unspecified or (addr.version == 6 and addr.ipv4_mapped is not None
                                       and _ip_blocked(str(addr.ipv4_mapped))))


def normalise_host(url_or_host: str) -> str:
    if "://" in url_or_host:
        host = urlsplit(url_or_host).hostname or ""
    else:
        host = url_or_host.split("/")[0].split(":")[0]
    return host.lower().rstrip(".")


def host_allowed(host: str, allowed: list[str]) -> bool:
    host = host.lower()
    return any(host == a or host.endswith("." + a) for a in allowed)


def check_url(url: str, allowed_hosts: list[str] | None = None) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise BlockedTarget(f"scheme not allowed: {parts.scheme}")
    host = (parts.hostname or "").lower()
    if not host:
        raise BlockedTarget("missing host")
    if allowed_hosts is not None and not host_allowed(host, allowed_hosts):
        raise BlockedTarget(f"host not in this asset's allow-list: {host}")
    if get_settings().allow_private_targets:
        return
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as e:
        raise BlockedTarget(f"cannot resolve {host}") from e
    for info in infos:
        if _ip_blocked(info[4][0]):
            raise BlockedTarget(f"{host} resolves to a blocked address")

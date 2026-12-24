"""Input validation and outbound URL checks."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

ALLOWED_SCHEMES = {"http", "https"}
BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}


class ValidationError(ValueError):
    pass


def validate_goal(text: str, max_chars: int = 2000) -> str:
    if text is None:
        raise ValidationError("Goal is required.")
    cleaned = " ".join(str(text).split())
    if not cleaned:
        raise ValidationError("Goal is empty.")
    if len(cleaned) > max_chars:
        raise ValidationError(f"Goal is longer than {max_chars} characters.")
    if "\x00" in cleaned:
        raise ValidationError("Goal contains invalid characters.")
    return cleaned


def validate_memory_query(text: str, max_chars: int = 200) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) > max_chars:
        raise ValidationError(f"Query is longer than {max_chars} characters.")
    return cleaned


_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _is_private_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        return True
    return any(addr in network for network in _BLOCKED_NETWORKS)


def assert_public_http_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise ValidationError(f"Blocked URL scheme: {parsed.scheme or 'missing'}")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in BLOCKED_HOSTS or host.endswith(".local"):
        raise ValidationError("Blocked host.")
    try:
        ipaddress.ip_address(host)
        if _is_private_ip(host):
            raise ValidationError("Blocked private address.")
    except ValueError as exc:
        if "Blocked" in str(exc):
            raise
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValidationError(f"Could not resolve host: {host}") from exc
    for info in infos:
        ip = info[4][0]
        if _is_private_ip(ip):
            raise ValidationError("Host resolves to a private address.")
    return url

"""
URL safety + access control helpers for the media downloader.

* ``is_safe_public_url`` blocks SSRF: only http(s), no credentials in the URL,
  and every resolved IP must be a public address (no localhost, LAN,
  link-local/cloud-metadata, multicast or reserved ranges).
* ``RateLimiter`` — sliding-window per-user request limit.
"""

import ipaddress
import socket
import time
from collections import defaultdict, deque
from typing import Callable, Optional
from urllib.parse import urlparse

import config


def _resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return list({info[4][0] for info in infos})


def is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return not (
        addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast
        or addr.is_reserved or addr.is_unspecified
    )


def is_safe_public_url(url: str, resolver: Optional[Callable[[str], list[str]]] = None) -> tuple[bool, str]:
    """Return (ok, reason). Refuses anything that could reach the host's own network."""
    resolver = resolver or _resolve
    text = (url or "").strip()
    if len(text) > 2048:
        return False, "URL is too long"
    try:
        parsed = urlparse(text)
    except ValueError:
        return False, "Malformed URL"
    if parsed.scheme not in ("http", "https"):
        return False, "Only http/https links are supported"
    if parsed.username or parsed.password:
        return False, "Links with embedded credentials are not allowed"
    host = parsed.hostname
    if not host:
        return False, "URL has no host"
    if host.lower() in ("localhost",) or host.lower().endswith((".local", ".internal", ".localhost")):
        return False, "Local addresses are not allowed"
    try:
        ips = resolver(host)
    except (socket.gaierror, UnicodeError, OSError):
        return False, "Could not resolve that host"
    if not ips:
        return False, "Could not resolve that host"
    if not all(is_public_ip(ip) for ip in ips):
        return False, "Private / internal network addresses are not allowed"
    return True, "ok"


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_USER_IDS


def is_allowed(user_id: int) -> bool:
    if is_admin(user_id):
        return True
    if config.ALLOWED_USER_IDS:
        return user_id in config.ALLOWED_USER_IDS
    return True  # public mode


class RateLimiter:
    def __init__(self, max_events: int, window_seconds: float = 3600.0):
        self.max_events = max_events
        self.window = window_seconds
        self._events: dict[int, deque] = defaultdict(deque)

    def allow(self, key: int, now: Optional[float] = None) -> bool:
        if self.max_events <= 0:
            return True
        now = now if now is not None else time.time()
        q = self._events[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max_events:
            return False
        q.append(now)
        return True

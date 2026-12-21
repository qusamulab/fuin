"""Fire-and-forget webhook delivery for pack completion notifications.

The URL is supplied per request, so it is a server-side request forgery
primitive unless it is checked: without validation an authenticated caller can
point fuin at ``http://169.254.169.254/`` or any host inside the deployment
network and have the pack result POSTed there.
"""

import asyncio
import ipaddress
import logging
import os
import re
import socket
from collections.abc import Iterable
from urllib.parse import urlsplit

import httpx

from fuin.config import parse_env_bool
from fuin.server.background import spawn

log = logging.getLogger(__name__)

_ALLOWED_SCHEMES = frozenset({"https"})


def _plain_http_allowed() -> bool:
    """Whether ``http://`` webhooks are permitted.

    Off by default: the payload carries the package name and pack report.
    """
    return parse_env_bool(os.environ.get("FUIN_WEBHOOK_ALLOW_HTTP"))


def _resolves_to_a_public_address(host: str) -> bool:
    """Whether every address ``host`` resolves to is publicly routable.

    All of them, not just the first: a name that returns both a public and a
    loopback address would otherwise pass here and connect to the loopback.
    """
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        log.warning("webhook host %s does not resolve: %s", host, exc)
        return False

    if not infos:
        return False

    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
        ):
            log.warning("refusing webhook to %s: %s is not a public address", host, address)
            return False
    return True


def is_safe_url(url: str) -> bool:
    """Whether ``url`` is a webhook target fuin is willing to call."""
    try:
        parts = urlsplit(url)
        parsed = httpx.URL(url)
    except ValueError, httpx.InvalidURL:
        return False
    allowed = _ALLOWED_SCHEMES | ({"http"} if _plain_http_allowed() else frozenset())
    if parts.scheme not in allowed:
        log.warning("refusing webhook: scheme %r not allowed", parts.scheme)
        return False
    if not parts.hostname or parts.username is not None or parsed.host != parts.hostname:
        return False
    if chat_provider(url) and parts.scheme != "https":
        return False
    return _resolves_to_a_public_address(parts.hostname)


def chat_provider(url: str) -> str | None:
    """Only recognize exact incoming webhook hosts and paths."""
    parts = urlsplit(url)
    if parts.hostname in {"hooks.slack.com", "hooks.slack-gov.com"} and parts.path.startswith(
        "/services/"
    ):
        return "slack"
    if parts.hostname in {
        "discord.com",
        "discordapp.com",
        "canary.discord.com",
        "ptb.discord.com",
    } and re.match(r"^/api/(?:v\d+/)?webhooks/", parts.path):
        return "discord"
    return None


def notification(url: str, payload: dict) -> dict:
    provider = chat_provider(url)
    if not provider:
        return payload
    result = payload["result"]
    # Manifest text is supplied by the uploader. Keep it out of mention/link markup.
    package = re.sub(r"[^a-zA-Z0-9._-]", "_", result["package_name"])[:255]
    title = (
        "Promoted to Production"
        if payload.get("event") == "release.production"
        else "Pack complete"
    )
    message = f"fuin · {title}\n{package}\nBuild {result['app_id']}"
    if provider == "slack":
        return {"text": message, "mrkdwn": False, "unfurl_links": False}
    return {"content": message, "allowed_mentions": {"parse": []}}


def parse_urls(*sources: str) -> list[str]:
    """Split each comma-separated source and return non-empty unique URLs in order.

    Unsafe targets are dropped here rather than at POST time, so a rejected URL
    is never stored against the app either.
    """
    seen: set[str] = set()
    out: list[str] = []
    for s in sources:
        for raw in (s or "").split(","):
            url = raw.strip()
            if url and url not in seen:
                seen.add(url)
                if is_safe_url(url):
                    out.append(url)
    return out


async def _post(url: str, payload: dict, *, timeout: float = 10.0) -> None:
    try:
        # The high-level client logs request URLs at INFO, including webhook tokens.
        # A single transport request also never follows redirects.
        async with asyncio.timeout(timeout), httpx.AsyncHTTPTransport() as transport:
            request = httpx.Request("POST", url, json=notification(url, payload))
            response = await transport.handle_async_request(request)
            await response.aclose()
            if not response.is_success:
                log.warning("webhook delivery returned HTTP %d", response.status_code)
    except (httpx.HTTPError, TimeoutError, OSError) as exc:
        log.warning("webhook delivery failed (%s)", type(exc).__name__)


def fire(urls: Iterable[str], payload: dict) -> None:
    """Schedule POSTs to every URL without awaiting them."""
    for url in urls:
        spawn(_post(url, payload))

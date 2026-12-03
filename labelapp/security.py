"""Keep Primo private to the person running it.

Primo has no login: it is meant to be opened only from the laptop it runs on. These checks make
sure that stays true even though websites you visit run in the same browser:

- Host check: only requests addressed to localhost / 127.0.0.1 / [::1] are served (plus the
  address given with --host). This blocks DNS rebinding, where a hostile page points its own
  domain at your laptop and then talks to Primo as if it were Primo's own page.
- Origin check: actions (POST, PUT, ...) must come from Primo's own page. Requests sent by another
  site's page are refused, including plain form uploads that browsers send without asking.
- Headers: no framing by other sites (stops "click Print" tricks in a hidden frame), scripts and
  styles only from Primo itself, no referrer.
- Access code: when Primo is started with --host for other computers, every visitor needs the
  code printed in the terminal at start-up.

Written as plain ASGI middleware so it wraps every response, static files included.
"""

from __future__ import annotations

import hmac
import os
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
COOKIE = "primo_access"

HEADERS = [
    (b"content-security-policy",
     b"default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
     b"font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
     b"form-action 'self'; object-src 'none'"),
    (b"x-frame-options", b"DENY"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
]


def _host_only(value: str) -> str:
    """'localhost:8000' -> 'localhost', '[::1]:8000' -> '[::1]'."""
    value = value.strip().lower()
    if value.startswith("["):
        return value[: value.find("]") + 1] if "]" in value else value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


class Guard:
    """ASGI middleware. Settings come from the environment so `python -m labelapp` can pass
    them to the app uvicorn imports: PRIMO_HOSTS (extra allowed host names, comma separated;
    "*" allows any) and PRIMO_ACCESS_CODE (required from every visitor when set)."""

    def __init__(self, app):
        self.app = app
        extra = {h.strip().lower() for h in os.environ.get("PRIMO_HOSTS", "").split(",") if h.strip()}
        self.any_host = "*" in extra
        self.hosts = LOCAL_HOSTS | {_host_only(h) for h in extra if h != "*"}
        self.code = os.environ.get("PRIMO_ACCESS_CODE", "")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        host = _host_only(headers.get("host", ""))

        if not self.any_host and host not in self.hosts:
            return await _reply(send, 421, "Primo only answers on localhost. Open http://localhost:8000 instead.")

        if scope["method"] not in SAFE_METHODS and not _same_origin(headers):
            return await _reply(send, 403, "Refused: this request didn't come from Primo's own page.")

        if self.code:
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            given = (query.get("code") or [""])[0]
            if given and hmac.compare_digest(given, self.code):
                # Swap the code in the address for a cookie, then reload without it.
                return await _redirect(send, scope.get("path", "/"),
                                       f"{COOKIE}={self.code}; HttpOnly; SameSite=Strict; Path=/")
            cookie = SimpleCookie(headers.get("cookie", ""))
            have = cookie[COOKIE].value if COOKIE in cookie else ""
            if not hmac.compare_digest(have, self.code):
                return await _reply(send, 401, "Primo needs its access code: open the address printed in the terminal.")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + HEADERS
            await send(message)

        return await self.app(scope, receive, send_with_headers)


def _same_origin(headers: dict) -> bool:
    """True if an action request came from Primo's own page (or from a tool that isn't a
    browser, such as curl, which sends neither header)."""
    origin = headers.get("origin")
    if origin is not None:
        if origin == "null":
            return False
        o = urlsplit(origin)
        return o.netloc.lower() == headers.get("host", "").lower()
    site = headers.get("sec-fetch-site")
    return site in (None, "same-origin", "none")


async def _reply(send, status: int, text: str):
    body = text.encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain; charset=utf-8"),
                            (b"content-length", str(len(body)).encode())] + HEADERS})
    await send({"type": "http.response.body", "body": body})


async def _redirect(send, location: str, cookie: str):
    await send({"type": "http.response.start", "status": 303,
                "headers": [(b"location", location.encode()), (b"set-cookie", cookie.encode()),
                            (b"content-length", b"0")] + HEADERS})
    await send({"type": "http.response.body", "body": b""})

"""Bounded HTTP collection: verified TLS, robots, rate limiting and provenance.

Only configured research sources are supported. This is not a public URL proxy
or a DNS-rebinding-resistant SSRF boundary.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

UA = "TractorAdvisorBot/0.1 (research; respects robots.txt; contact: local)"
BASE = pathlib.Path(__file__).resolve().parent.parent
CACHE = BASE / "data" / "cache"
PROVENANCE = BASE / "data" / "provenance.jsonl"
MAX_BODY = 2 * 1024 * 1024
_last_hit: dict[str, float] = {}


def validate_url(url: str) -> urllib.parse.SplitResult:
    parts = urllib.parse.urlsplit(url)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or any(ord(char) <= 32 or ord(char) == 127 for char in url)
    ):
        raise ValueError("only HTTP(S) URLs without credentials or control characters")
    return parts


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = validate_url(newurl)
        if (
            urllib.parse.urlsplit(req.full_url).scheme == "https"
            and target.scheme != "https"
        ):
            raise urllib.error.URLError("HTTPS downgrade rejected")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url: str, limit: int, timeout: int) -> tuple[int, bytes]:
    validate_url(url)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        SafeRedirect(),
    )
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(request, timeout=timeout) as response:
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("HTTP response exceeds the collection size limit")
        return getattr(response, "status", 200), body


def _robots_allowed(url: str, ua: str = UA) -> bool:
    parts = validate_url(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        _, body = _download(robots_url, 128 * 1024, 10)
    except urllib.error.HTTPError as error:
        return error.code in (404, 410)
    except (OSError, ValueError):
        return False
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(body.decode("utf-8", "replace").splitlines())
    return parser.can_fetch(ua, url)


def _rate_limit(netloc: str, min_interval: float) -> None:
    now = time.time()
    wait = min_interval - (now - _last_hit.get(netloc, 0.0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[netloc] = time.time()


def _log(url: str, status: int, n: int, via: str) -> None:
    PROVENANCE.parent.mkdir(parents=True, exist_ok=True)
    record = dict(
        url=url,
        status=status,
        bytes=n,
        via=via,
        fetched_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )
    with PROVENANCE.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


def fetch(
    url: str, *, use_cache: bool = True, timeout: int = 15, min_interval: float = 1.0
) -> bytes:
    parts = validate_url(url)
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()[:32]
    cached = CACHE / f"{key}.bin"
    if use_cache and cached.exists():
        body = cached.read_bytes()
        _log(url, 0, len(body), "cache")
        return body
    if not _robots_allowed(url):
        raise PermissionError("robots.txt disallows collection or cannot be verified")
    _rate_limit(parts.netloc, min_interval)
    status, body = _download(url, MAX_BODY, timeout)
    cached.write_bytes(body)
    _log(url, status, len(body), "net")
    return body

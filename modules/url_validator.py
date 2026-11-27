"""URL validation, link classification and SSRF-safe fetching.

Every request made by LinkGenius AI goes through ``safe_fetch`` which:
  * only allows http/https on a small set of ports,
  * resolves DNS and blocks private / loopback / link-local / reserved addresses,
  * follows redirects manually and re-validates EVERY redirect destination,
  * enforces connect/read/total time limits and a response-size limit,
  * never executes anything it downloads.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlparse

import requests

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 LinkGeniusAI/1.0"
)
MAX_URL_LENGTH = 2048
CONNECT_TIMEOUT = 6
READ_TIMEOUT = 15
TOTAL_TIMEOUT = 30
MAX_REDIRECTS = 5
MAX_BYTES_DEFAULT = 3 * 1024 * 1024
MAX_BYTES_PDF = 25 * 1024 * 1024
MAX_BYTES_DOCX = 15 * 1024 * 1024
ALLOWED_PORTS = {80, 443, 8080, 8443}

BLOCKED_HOSTS = {"localhost", "metadata.google.internal", "metadata"}
BLOCKED_SUFFIXES = (
    ".local", ".localhost", ".internal", ".intranet", ".lan", ".home",
    ".corp", ".localdomain", ".private",
)

LINK_TYPE_LABELS = {
    "youtube": "YouTube video",
    "github": "GitHub repository",
    "gdoc": "Google Docs / Sheets / Slides",
    "gdrive": "Google Drive file",
    "pdf": "PDF document",
    "social": "Social media page",
    "website": "Website",
}

YOUTUBE_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "youtube-nocookie.com"}
SOCIAL_DOMAINS = (
    "twitter.com", "x.com", "facebook.com", "instagram.com", "linkedin.com", "tiktok.com",
    "reddit.com", "threads.net", "t.me", "pinterest.com", "snapchat.com", "mastodon.social",
)


class URLValidationError(ValueError):
    """Raised when a URL is malformed or not allowed. Message is user-friendly."""


class FetchError(Exception):
    """Raised when content could not be retrieved. Message is user-friendly."""

    def __init__(self, message: str, kind: str = "error", status: int | None = None):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status = status


@dataclass
class FetchResult:
    url: str
    status: int
    headers: dict
    content: bytes
    truncated: bool
    redirects: list

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()


# --------------------------------------------------------------------------- validation
def normalize_url(raw) -> str:
    if raw is None:
        raise URLValidationError("Please paste a link first.")
    url = str(raw).strip().strip("<>\"'")
    if not url:
        raise URLValidationError("Please paste a link first.")
    if re.search(r"\s", url):
        raise URLValidationError(
            "That doesn't look like a single link because it contains spaces. Please paste one link at a time."
        )
    if len(url) > MAX_URL_LENGTH:
        raise URLValidationError("That link is too long to be a valid web address.")
    if "://" in url:
        scheme = url.split("://", 1)[0].lower()
        if scheme not in ("http", "https"):
            raise URLValidationError(f"Only http:// and https:// links are supported (got “{scheme}://”).")
    elif url.lower().startswith(("javascript:", "data:", "file:", "mailto:", "tel:", "ftp:", "vbscript:", "blob:")):
        raise URLValidationError("Only http:// and https:// links are supported.")
    else:
        url = "https://" + url.lstrip("/")
    return url


def _ip_is_public(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return bool(ip.is_global and not ip.is_multicast)


_PRIVATE_MSG = (
    "This link points to a private or internal network address, so it was blocked for security reasons."
)


def resolve_public_ips(host: str, port: int | None) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise URLValidationError(
            "We couldn't find that website. Please check the spelling of the address and try again."
        )
    ips = sorted({info[4][0] for info in infos})
    if not ips:
        raise URLValidationError("We couldn't find that website. Please check the address and try again.")
    for ip in ips:
        if not _ip_is_public(ip):
            raise URLValidationError(_PRIVATE_MSG)
    return ips


def validate_url(raw, resolve: bool = True) -> str:
    """Validate and normalize a URL. Returns the normalized URL or raises URLValidationError."""
    url = normalize_url(raw)
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise URLValidationError("That isn't a valid web address. Please check it and try again.")
    if not host:
        raise URLValidationError("That isn't a valid web address. Please check it and try again.")
    if parsed.username or parsed.password:
        raise URLValidationError("Links that contain a username or password are not supported for security reasons.")
    host = host.lower().rstrip(".")
    if host in BLOCKED_HOSTS or host.endswith(BLOCKED_SUFFIXES):
        raise URLValidationError(_PRIVATE_MSG)
    if port is not None and port not in ALLOWED_PORTS:
        raise URLValidationError("Links using unusual network ports are not supported for security reasons.")
    try:
        ipaddress.ip_address(host)
        if not _ip_is_public(host):
            raise URLValidationError(_PRIVATE_MSG)
    except ValueError:
        if "." not in host or not re.fullmatch(r"[a-z0-9\-\.\u00a1-\uffff]+", host):
            raise URLValidationError("That doesn't look like a valid website address (for example: example.com).")
    if resolve:
        resolve_public_ips(host, port)
    return url


# --------------------------------------------------------------------------- classification
def _bare_host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def classify_url(url: str) -> str:
    parsed = urlparse(url)
    host = _bare_host(url)
    path = parsed.path or ""
    if host in YOUTUBE_HOSTS:
        return "youtube"
    if host == "github.com":
        return "github"
    if host == "docs.google.com" and re.match(r"^/(document|spreadsheets|presentation)/d/", path):
        return "gdoc"
    if host == "drive.google.com":
        return "gdrive"
    if path.lower().endswith(".pdf"):
        return "pdf"
    if any(host == d or host.endswith("." + d) for d in SOCIAL_DOMAINS):
        return "social"
    return "website"


def extract_video_id(url: str) -> str | None:
    parsed = urlparse(url)
    host = _bare_host(url)
    vid = None
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
    else:
        qs = parse_qs(parsed.query)
        if "v" in qs:
            vid = qs["v"][0]
        else:
            m = re.match(r"^/(?:shorts|embed|live|v)/([^/?#]+)", parsed.path)
            if m:
                vid = m.group(1)
    if vid and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        return vid
    return None


def extract_google_id(url: str) -> str | None:
    parsed = urlparse(url)
    m = re.search(r"/d/([A-Za-z0-9_-]{10,})", parsed.path)
    if m:
        return m.group(1)
    qs = parse_qs(parsed.query)
    if "id" in qs and re.fullmatch(r"[A-Za-z0-9_-]{10,}", qs["id"][0]):
        return qs["id"][0]
    return None


# --------------------------------------------------------------------------- safe fetching
def _map_request_error(exc: Exception) -> FetchError:
    if isinstance(exc, requests.exceptions.SSLError):
        return FetchError("The site's security certificate could not be verified, so no connection was made.", "network")
    if isinstance(exc, requests.exceptions.Timeout):
        return FetchError("The website took too long to respond (timeout). Please try again later.", "timeout")
    if isinstance(exc, requests.exceptions.ConnectionError):
        return FetchError("We couldn't connect to that website. It may be offline or blocking connections.", "network")
    return FetchError(f"The request failed ({type(exc).__name__}).", "network")


def _check_status(resp: requests.Response) -> None:
    code = resp.status_code
    if code < 400:
        return
    if code in (401, 403, 999):
        raise FetchError(
            f"The website refused access (HTTP {code}). Many sites require a login or block automated requests, "
            "so this content can't be analyzed.", "blocked", code)
    if code in (404, 410):
        raise FetchError(f"The page was not found (HTTP {code}). It may have been removed or the link is wrong.", "http", code)
    if code == 429:
        raise FetchError("The website is rate-limiting requests (HTTP 429). Please try again in a few minutes.", "blocked", code)
    if code == 451:
        raise FetchError("The page is unavailable for legal reasons (HTTP 451).", "blocked", code)
    if code >= 500:
        raise FetchError(f"The website had a server error (HTTP {code}). Please try again later.", "http", code)
    raise FetchError(f"The website returned an error (HTTP {code}).", "http", code)


def safe_fetch(
    url: str,
    *,
    max_bytes: int = MAX_BYTES_DEFAULT,
    type_limits: dict | None = None,
    headers: dict | None = None,
    timeout: tuple = (CONNECT_TIMEOUT, READ_TIMEOUT),
    max_redirects: int = MAX_REDIRECTS,
) -> FetchResult:
    """Fetch a public URL safely. Raises FetchError / URLValidationError."""
    session = requests.Session()
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.5",
        "Accept-Language": "en-US,en;q=0.9",
    }
    hdrs.update(headers or {})
    origin_host = (urlparse(url).hostname or "").lower()
    deadline = time.monotonic() + TOTAL_TIMEOUT
    current = url
    chain: list[str] = []
    try:
        for hop in range(max_redirects + 1):
            try:
                current = validate_url(current)
            except URLValidationError as exc:
                if hop == 0:
                    raise
                raise FetchError(f"The link redirects to a destination that is not allowed: {exc}", "unsafe")
            if (urlparse(current).hostname or "").lower() != origin_host:
                # never leak credentials to a different host after a redirect
                for h in ("Authorization", "Cookie"):
                    hdrs.pop(h, None)
            try:
                resp = session.get(current, headers=hdrs, timeout=timeout, stream=True, allow_redirects=False)
            except requests.exceptions.RequestException as exc:
                raise _map_request_error(exc)
            try:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("Location")
                    if not location:
                        raise FetchError("The website redirected without saying where.", "http", resp.status_code)
                    chain.append(current)
                    current = urljoin(current, location)
                    continue
                _check_status(resp)
                ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
                limit = (type_limits or {}).get(ctype, max_bytes)
                chunks: list[bytes] = []
                size = 0
                truncated = False
                try:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        if time.monotonic() > deadline:
                            raise FetchError("The website took too long to send its content (timeout).", "timeout")
                        size += len(chunk)
                        if size > limit:
                            keep = len(chunk) - (size - limit)
                            chunks.append(chunk[:max(keep, 0)])
                            truncated = True
                            break
                        chunks.append(chunk)
                except requests.exceptions.RequestException as exc:
                    raise _map_request_error(exc)
                return FetchResult(
                    url=current, status=resp.status_code,
                    headers={k.lower(): v for k, v in resp.headers.items()},
                    content=b"".join(chunks), truncated=truncated, redirects=chain,
                )
            finally:
                resp.close()
        raise FetchError("The link redirects too many times.", "http")
    finally:
        session.close()

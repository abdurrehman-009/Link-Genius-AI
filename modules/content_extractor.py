"""Content extraction for every supported link type.

``extract_content(url)`` returns a plain dict (JSON-serialisable):
    url, final_url, link_type, category, site_name, title, description, text,
    headings, metadata, favicon, status ("full" | "partial" | "none"), limitations[]
It never invents content: whatever could not be retrieved is listed in ``limitations``.
"""
from __future__ import annotations

import json
import re
from typing import Callable, Optional
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import BeautifulSoup
from bs4.dammit import UnicodeDammit

from . import get_secret, pdf_handler, youtube_handler
from .url_validator import (
    LINK_TYPE_LABELS, MAX_BYTES_DOCX, MAX_BYTES_PDF, FetchError, FetchResult, URLValidationError,
    classify_url, extract_google_id, extract_video_id, safe_fetch, validate_url,
)

MAX_TEXT_CHARS = 150_000
MIN_FULL_TEXT = 300
Progress = Callable[[float, str], None]

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TYPE_LIMITS = {
    "application/pdf": MAX_BYTES_PDF,
    "application/octet-stream": MAX_BYTES_PDF,
    DOCX_TYPE: MAX_BYTES_DOCX,
    "application/zip": MAX_BYTES_DOCX,
}
TEXT_TYPES = {"application/json", "application/xml", "text/xml", "application/rss+xml", "application/atom+xml"}
CHALLENGE_MARKERS = (
    "just a moment", "attention required", "enable javascript and cookies", "checking your browser",
    "verify you are human", "access denied", "are you a robot", "captcha", "request blocked",
)
GITHUB_RESERVED = {
    "features", "pricing", "about", "login", "signup", "topics", "marketplace", "orgs", "settings",
    "explore", "sponsors", "enterprise", "collections", "trending", "search", "notifications", "pulls",
    "issues", "new", "apps", "customer-stories", "security", "readme", "solutions", "resources", "premium-support",
}
NEWS_HOSTS = ("bbc.", "cnn.", "reuters.", "nytimes.", "theguardian.", "dawn.com", "aljazeera.", "apnews.", "bloomberg.", "washingtonpost.")
LEARNING_HOSTS = ("coursera.", "udemy.", "edx.", "khanacademy.", "udacity.", "futurelearn.", "skillshare.", "pluralsight.", "codecademy.", "freecodecamp.")
EDU_HOSTS = ("w3schools.", "geeksforgeeks.", "tutorialspoint.", "britannica.", "mit.edu")


# --------------------------------------------------------------------------- helpers
def _host(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _favicon(host: str) -> str:
    return f"https://www.google.com/s2/favicons?domain={host}&sz=64" if host else ""


def _blank(url: str, link_type: str) -> dict:
    host = _host(url)
    return {
        "url": url, "final_url": url, "link_type": link_type,
        "category": LINK_TYPE_LABELS.get(link_type, "Website"), "site_name": host,
        "title": "", "description": "", "text": "", "headings": [], "metadata": {},
        "favicon": _favicon(host), "status": "none", "limitations": [],
        "force_partial": False, "error_kind": "", "hints": {},
    }


def _title_from_path(url: str) -> str:
    seg = unquote(urlparse(url).path.rstrip("/").split("/")[-1])
    seg = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", seg)
    return re.sub(r"[-_]+", " ", seg).strip()


def _filename_from_headers(headers: dict) -> str:
    cd = headers.get("content-disposition", "")
    m = re.search(r"filename\*=(?:UTF-8|utf-8)''([^;]+)", cd)
    if m:
        name = unquote(m.group(1))
    else:
        m = re.search(r'filename="?([^";]+)"?', cd)
        name = m.group(1) if m else ""
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name).strip()


def _decode(body: bytes) -> str:
    return UnicodeDammit(body, is_html=True).unicode_markup or body.decode("utf-8", "replace")


def _guess_category(d: dict) -> str:
    if d["link_type"] != "website" or d["category"] not in ("Website", LINK_TYPE_LABELS["website"]):
        return d["category"]
    host, path = _host(d["final_url"]), urlparse(d["final_url"]).path.lower()
    ld = {t.lower() for t in d.get("hints", {}).get("ld_types", [])}
    og = (d.get("hints", {}).get("og_type") or "").lower()
    if host.endswith("wikipedia.org"):
        return "Encyclopedia article"
    if ld & {"newsarticle", "reportagenewsarticle"} or any(h in host for h in NEWS_HOSTS):
        return "News article"
    if ld & {"product", "offer"} or og == "product":
        return "Product page"
    if ld & {"course"} or any(h in host for h in LEARNING_HOSTS):
        return "Online learning platform"
    if ld & {"scholarlyarticle"} or host.endswith("arxiv.org"):
        return "Research paper"
    if ld & {"techarticle", "apireference"} or host.startswith(("docs.", "developer.", "developers.")) or "/docs" in path:
        return "Public documentation"
    if ld & {"article", "blogposting"} or og == "article":
        return "Article / blog post"
    if host.endswith(".edu") or any(h in host for h in EDU_HOSTS):
        return "Educational website"
    if ld & {"softwareapplication", "webapplication"}:
        return "Software / online tool"
    return "Website"


def _finalize(d: dict) -> None:
    text = re.sub(r"[ \t]+\n", "\n", d.get("text") or "")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
        d["limitations"].append(f"The content is very long; only the first {MAX_TEXT_CHARS:,} characters were kept.")
    d["text"] = text
    d["title"] = (d["title"] or "").strip()[:300]
    d["description"] = (d["description"] or "").strip()[:1000]
    d["site_name"] = (d["site_name"] or "").strip()
    if len(text) >= MIN_FULL_TEXT and not d.get("force_partial"):
        d["status"] = "full"
    elif text or d["title"] or d["description"]:
        d["status"] = "partial"
        if not d["limitations"]:
            d["limitations"].append(
                "Only limited information (such as the title, description or a short text) could be retrieved; "
                "the full content was not available.")
    else:
        d["status"] = "none"
        if not d["limitations"]:
            d["limitations"].append("No readable content could be retrieved from this link.")
    d["category"] = _guess_category(d)
    d.pop("hints", None)
    d.pop("force_partial", None)


# --------------------------------------------------------------------------- generic HTML
def _meta(soup, *names) -> str:
    for n in names:
        for attr in ("property", "name"):
            tag = soup.find("meta", attrs={attr: n})
            if tag and (tag.get("content") or "").strip():
                return tag["content"].strip()
    return ""


def _ld_types(soup) -> list[str]:
    types: set[str] = set()
    for s in soup.find_all("script", type="application/ld+json")[:10]:
        try:
            obj = json.loads(s.string or s.get_text() or "")
        except ValueError:
            continue
        stack, guard = [obj], 0
        while stack and guard < 500:
            guard += 1
            o = stack.pop()
            if isinstance(o, list):
                stack.extend(o[:50])
            elif isinstance(o, dict):
                t = o.get("@type")
                if isinstance(t, str):
                    types.add(t)
                elif isinstance(t, list):
                    types.update(x for x in t if isinstance(x, str))
                if "@graph" in o:
                    stack.append(o["@graph"])
    return sorted(types)


def _fill_html(d: dict, body: bytes, final_url: str, truncated: bool) -> None:
    html_str = _decode(body)
    soup = BeautifulSoup(html_str, "html.parser")
    title = _meta(soup, "og:title", "twitter:title")
    if not title and soup.title and soup.title.string:
        title = soup.title.string.strip()
    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else ""
    d["title"] = re.sub(r"\s+", " ", title)
    d["description"] = _meta(soup, "og:description", "description", "twitter:description")
    d["site_name"] = _meta(soup, "og:site_name", "application-name") or _host(final_url)
    meta = {
        "Author": _meta(soup, "author", "article:author"),
        "Published": _meta(soup, "article:published_time", "datePublished", "date")[:25],
        "Language": (soup.html.get("lang") if soup.html else "") or "",
        "Keywords": _meta(soup, "keywords")[:200],
        "Page type (Open Graph)": _meta(soup, "og:type"),
    }
    canon = soup.find("link", rel="canonical")
    if canon and canon.get("href"):
        meta["Canonical URL"] = canon["href"][:300]
    d["metadata"] = {k: v for k, v in meta.items() if v}
    d["hints"] = {"og_type": meta.get("Page type (Open Graph)", ""), "ld_types": _ld_types(soup)}
    heads, seen = [], set()
    for tag in soup.find_all(["h1", "h2", "h3"]):
        t = re.sub(r"\s+", " ", tag.get_text(" ", strip=True))
        if 3 <= len(t) <= 200 and t not in seen:
            seen.add(t)
            heads.append(t)
        if len(heads) >= 40:
            break
    d["headings"] = heads

    text = ""
    try:
        import trafilatura
        text = trafilatura.extract(html_str, url=final_url, include_comments=False,
                                   include_tables=True, favor_recall=True) or ""
    except Exception:
        text = ""
    if len(text) < 200:  # fallback: plain visible text (scripts are removed, never executed)
        for t in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "iframe"]):
            t.decompose()
        node = soup.find("main") or soup.find("article") or soup.body or soup
        fallback = node.get_text("\n", strip=True)
        if len(fallback) > len(text):
            text = fallback
    d["text"] = text

    low = (d["title"] + " " + text[:400]).lower()
    if len(text) < 1200 and any(m in low for m in CHALLENGE_MARKERS):
        d["limitations"].append("The website returned a bot-check or access-denied page instead of its real content.")
        d["text"], d["title"], d["description"], d["headings"] = "", "", "", []
        d["error_kind"] = "blocked"
    elif len(text) < MIN_FULL_TEXT:
        d["limitations"].append(
            "Very little readable text was found. The page may load its content with JavaScript "
            "(which LinkGenius AI does not run) or may require a login.")
    if truncated:
        d["limitations"].append("The page is very large; only the first part of it was read.")


# --------------------------------------------------------------------------- routing of downloaded bytes
def _fill_from_fetch(d: dict, fetch: FetchResult, google: bool = False) -> None:
    body, ctype = fetch.content, fetch.content_type
    d["final_url"] = fetch.url
    host = _host(fetch.url)
    if host and d["link_type"] == "website":
        d["site_name"], d["favicon"] = host, _favicon(host)
    fname = _filename_from_headers(fetch.headers)

    if body.startswith(b"%PDF-") or ctype == "application/pdf":
        if fetch.truncated:
            raise FetchError("This PDF is larger than the 25 MB limit and can't be analyzed.", "too_large")
        res = pdf_handler.extract_pdf(body)
        d["link_type"], d["category"] = "pdf", LINK_TYPE_LABELS["pdf"]
        d["title"] = res["title"] or fname or _title_from_path(fetch.url)
        d["text"] = res["text"]
        d["limitations"].extend(res["limitations"])
        d["metadata"] = {k: str(v) for k, v in
                         {"Pages": res["pages"], "Author": res["author"]}.items() if v}
        return
    if ctype == DOCX_TYPE or (body[:2] == b"PK" and ctype in ("application/octet-stream", "application/zip", "")):
        try:
            if fetch.truncated:
                raise FetchError("This Word document is larger than the 15 MB limit.", "too_large")
            res = pdf_handler.extract_docx(body)
            d["category"] = "Word document"
            d["title"] = fname or _title_from_path(fetch.url)
            d["text"] = res["text"]
            d["limitations"].extend(res["limitations"])
            return
        except ValueError:
            pass  # not a docx; fall through to "unsupported"
    is_html = "html" in ctype or (ctype in ("", "application/octet-stream") and
                                  body[:300].lstrip().lower().startswith((b"<!doctype html", b"<html")))
    if is_html:
        if google:
            raise FetchError(
                "This Google file is private, restricted, or needs a confirmation step. LinkGenius AI only reads "
                "files shared as “Anyone with the link can view” and never signs in on your behalf.", "blocked")
        _fill_html(d, body, fetch.url, fetch.truncated)
        return
    if ctype.startswith("text/") or ctype in TEXT_TYPES:
        d["text"] = UnicodeDammit(body).unicode_markup or body.decode("utf-8", "replace")
        d["title"] = fname or _title_from_path(fetch.url) or host
        d["category"] = "Text document"
        if fetch.truncated:
            d["limitations"].append("The file is large; only the first part of it was read.")
        return
    d["error_kind"] = "unsupported"
    d["limitations"].append(
        f"Unsupported content type ({ctype or 'unknown'}). LinkGenius AI can analyze web pages, PDFs, "
        "Word (.docx) files and plain-text files.")


# --------------------------------------------------------------------------- handlers
def _handle_web(url: str, data: dict, cb: Progress) -> None:
    fetch = safe_fetch(url, type_limits=TYPE_LIMITS)
    cb(0.55, "Extracting title, headings and main text…")
    _fill_from_fetch(data, fetch)


def _handle_social(url: str, data: dict, cb: Progress) -> None:
    data["limitations"].append(
        "Social media platforms usually require a login and block automated access, so only public preview "
        "information (if any) could be read.")
    data["force_partial"] = True
    _handle_web(url, data, cb)


def _handle_youtube(url: str, data: dict, cb: Progress) -> None:
    vid = extract_video_id(url)
    if not vid:
        data["limitations"].append("This YouTube link doesn't point to a single video (channel, playlist and "
                                   "search pages are not supported).")
        return
    cb(0.45, "Reading video details…")
    info = youtube_handler.get_video_info(vid)
    cb(0.6, "Fetching the transcript (if available)…")
    data["title"], data["site_name"] = info["title"], "YouTube"
    data["description"] = info["description"][:1000]
    data["category"] = "YouTube video"
    data["metadata"] = {k: v for k, v in {
        "Channel": info["channel"], "Duration": info["duration"], "Published": info["published"],
        "Keywords": ", ".join(info["keywords"]), "Transcript language": info["transcript_lang"],
    }.items() if v}
    parts = [f"Video title: {info['title']}", f"Channel: {info['channel']}"]
    if info["duration"]:
        parts.append(f"Duration: {info['duration']}")
    if info["description"]:
        parts.append("Video description:\n" + info["description"])
    if info["transcript"]:
        parts.append(f"Transcript ({info['transcript_lang'] or 'unknown language'}):\n" + info["transcript"])
    else:
        data["force_partial"] = True
    data["text"] = "\n\n".join(parts)
    data["limitations"].extend(info["limitations"])


def _gh(url: str, accept: str = "application/vnd.github+json", max_bytes: int = 2_000_000) -> FetchResult:
    headers = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28"}
    token = get_secret("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        return safe_fetch(url, headers=headers, max_bytes=max_bytes)
    except FetchError as exc:
        if exc.status == 404:
            raise FetchError("That GitHub page wasn't found. It may not exist or may be private.", "http", 404)
        if exc.status in (403, 429):
            raise FetchError("GitHub's public API rate limit was reached. Try again later, or add a GITHUB_TOKEN "
                             "in the app settings.", "blocked", exc.status)
        raise


def _handle_github(url: str, data: dict, cb: Progress) -> None:
    parts = [p for p in urlparse(url).path.split("/") if p]
    valid = re.compile(r"^[A-Za-z0-9_.-]+$")
    if not parts or parts[0].lower() in GITHUB_RESERVED or not valid.match(parts[0]):
        data["link_type"], data["category"] = "website", "Website"
        return _handle_web(url, data, cb)
    data["site_name"] = "GitHub"
    if len(parts) == 1:
        user = parts[0]
        info = json.loads(_gh(f"https://api.github.com/users/{user}").content.decode("utf-8", "replace"))
        repos = []
        try:
            rl = json.loads(_gh(f"https://api.github.com/users/{user}/repos?sort=updated&per_page=15").content)
            repos = [f"- {r['name']}: {r.get('description') or 'no description'} "
                     f"({r.get('language') or 'n/a'}, ★{r.get('stargazers_count', 0)})" for r in rl]
        except (FetchError, ValueError, KeyError):
            data["limitations"].append("The user's repository list could not be retrieved.")
        data["title"] = f"{info.get('name') or user} (@{user}) on GitHub"
        data["description"] = info.get("bio") or ""
        data["category"] = "GitHub profile"
        data["metadata"] = {k: str(v) for k, v in {
            "Public repositories": info.get("public_repos"), "Followers": info.get("followers"),
            "Company": info.get("company"), "Location": info.get("location"), "Joined": (info.get("created_at") or "")[:10],
        }.items() if v not in (None, "")}
        data["text"] = "\n".join([f"GitHub user: {user}", f"Name: {info.get('name') or ''}",
                                  f"Bio: {info.get('bio') or ''}", "Recently updated repositories:"] + repos)
        return
    owner, repo = parts[0], re.sub(r"\.git$", "", parts[1])
    if not valid.match(repo):
        raise FetchError("That doesn't look like a valid GitHub repository link.", "invalid")
    cb(0.4, "Reading repository details…")
    base = f"https://api.github.com/repos/{owner}/{repo}"
    info = json.loads(_gh(base).content.decode("utf-8", "replace"))
    langs, readme, files = {}, "", []
    try:
        langs = json.loads(_gh(base + "/languages").content)
    except (FetchError, ValueError):
        pass
    cb(0.55, "Reading the README…")
    try:
        readme = _decode(_gh(base + "/readme", accept="application/vnd.github.raw+json", max_bytes=1_000_000).content)
    except FetchError:
        data["limitations"].append("The repository has no README (or it could not be read).")
    try:
        files = [f["name"] + ("/" if f.get("type") == "dir" else "") for f in json.loads(_gh(base + "/contents").content)][:60]
    except (FetchError, ValueError, TypeError, KeyError):
        pass
    total = sum(v for v in langs.values() if isinstance(v, int)) or 1
    lang_txt = ", ".join(f"{k} {v * 100 // total}%" for k, v in sorted(langs.items(), key=lambda x: -x[1])[:6])
    lic = (info.get("license") or {}).get("name") or ""
    data["title"] = info.get("full_name") or f"{owner}/{repo}"
    data["description"] = info.get("description") or ""
    data["category"] = "GitHub repository"
    data["metadata"] = {k: str(v) for k, v in {
        "Stars": info.get("stargazers_count"), "Forks": info.get("forks_count"), "Open issues": info.get("open_issues_count"),
        "Main language": info.get("language"), "Languages": lang_txt, "License": lic,
        "Topics": ", ".join(info.get("topics") or []), "Created": (info.get("created_at") or "")[:10],
        "Last push": (info.get("pushed_at") or "")[:10], "Default branch": info.get("default_branch"),
        "Archived": "yes" if info.get("archived") else "", "Homepage": info.get("homepage"),
    }.items() if v not in (None, "")}
    lines = [f"Repository: {data['title']}", f"Description: {data['description']}"]
    lines += [f"{k}: {v}" for k, v in data["metadata"].items()]
    if files:
        lines.append("Top-level files and folders: " + ", ".join(files))
    if readme:
        lines.append("\nREADME:\n" + readme)
    data["text"] = "\n".join(lines)
    if len(parts) > 2 and parts[2] in ("blob", "tree", "issues", "pull", "pulls", "wiki", "releases",
                                       "discussions", "commit", "commits", "actions"):
        data["limitations"].append("The link points to a specific file, folder or page inside the repository; "
                                   "the repository overview was analyzed instead.")


def _handle_gdoc(url: str, data: dict, cb: Progress) -> None:
    m = re.search(r"/(document|spreadsheets|presentation)/d/([A-Za-z0-9_-]+)", urlparse(url).path)
    if not m:
        raise FetchError("That Google link isn't recognised.", "invalid")
    kind, doc_id = m.groups()
    data["site_name"] = {"document": "Google Docs", "spreadsheets": "Google Sheets", "presentation": "Google Slides"}[kind]
    data["category"] = data["site_name"] + " file"
    base = f"https://docs.google.com/{kind}/d/{doc_id}/export"
    if kind == "spreadsheets":
        parsed = urlparse(url)
        gid = (parse_qs(parsed.query).get("gid") or [""])[0] or (re.search(r"gid=(\d+)", parsed.fragment or "") or [None, ""])[1]
        export = f"{base}?format=csv" + (f"&gid={gid}" if gid else "")
        data["limitations"].append("Only one sheet (tab) can be read at a time; formulas are exported as values.")
    else:
        export = f"{base}?format=txt"
    cb(0.5, "Reading the shared Google file…")
    fetch = safe_fetch(export, max_bytes=3 * 1024 * 1024)
    if (urlparse(fetch.url).hostname or "").startswith("accounts.google.") or fetch.content_type.startswith("text/html"):
        raise FetchError("This Google file is private or restricted. LinkGenius AI only reads files shared as "
                         "“Anyone with the link can view” and never signs in on your behalf. (Some Slides files "
                         "also can't be exported as text.)", "blocked")
    text = fetch.content.decode("utf-8-sig", "replace")
    data["final_url"] = url
    data["text"] = text
    data["title"] = _filename_from_headers(fetch.headers) or f"Untitled {kind}"
    if fetch.truncated:
        data["limitations"].append("The file is large; only the first part of it was read.")


def _handle_gdrive(url: str, data: dict, cb: Progress) -> None:
    data["site_name"] = "Google Drive"
    path = urlparse(url).path
    if "/folders/" in path:
        data["limitations"].append("Google Drive folders can't be analyzed. Share a link to a single file instead.")
        return
    fid = extract_google_id(url)
    if not fid:
        raise FetchError("That Google Drive link isn't recognised.", "invalid")
    cb(0.5, "Reading the shared Drive file…")
    fetch = safe_fetch(f"https://drive.google.com/uc?export=download&id={fid}", type_limits=TYPE_LIMITS)
    _fill_from_fetch(data, fetch, google=True)
    data["final_url"] = url
    data["site_name"], data["favicon"] = "Google Drive", _favicon("drive.google.com")


HANDLERS = {
    "youtube": _handle_youtube, "github": _handle_github, "gdoc": _handle_gdoc,
    "gdrive": _handle_gdrive, "social": _handle_social, "pdf": _handle_web, "website": _handle_web,
}


def extract_content(raw_url, progress: Optional[Progress] = None) -> dict:
    """Validate, fetch and extract. Raises URLValidationError for invalid/blocked URLs only."""
    cb: Progress = progress or (lambda frac, msg: None)
    cb(0.05, "Validating the link…")
    url = validate_url(raw_url)
    link_type = classify_url(url)
    data = _blank(url, link_type)
    cb(0.2, f"Detected: {LINK_TYPE_LABELS.get(link_type, 'Website')}")
    try:
        cb(0.3, "Retrieving the public content…")
        HANDLERS.get(link_type, _handle_web)(url, data, cb)
    except FetchError as exc:
        data["limitations"].append(exc.message)
        data["error_kind"] = exc.kind
    except URLValidationError as exc:
        data["limitations"].append(str(exc))
        data["error_kind"] = "unsafe"
    except (ValueError, KeyError, TypeError) as exc:
        data["limitations"].append(f"The content could not be understood ({type(exc).__name__}).")
        data["error_kind"] = "parse"
    except Exception as exc:  # never crash the UI
        data["limitations"].append(f"An unexpected problem occurred while reading this link ({type(exc).__name__}).")
        data["error_kind"] = "unexpected"
    cb(0.65, "Preparing the extracted content…")
    _finalize(data)
    return data

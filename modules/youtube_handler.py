"""YouTube metadata and transcript retrieval (public videos only)."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from urllib.parse import quote

from bs4 import BeautifulSoup

from .url_validator import FetchError, safe_fetch

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_TRANSCRIPT_CHARS = 120_000
PREFERRED_LANGS = ["en", "en-US", "en-GB", "ur", "hi"]

_TRANSCRIPT_ERRORS = {
    "TranscriptsDisabled": "Subtitles are disabled for this video, so no transcript was available.",
    "NoTranscriptFound": "No transcript is available for this video.",
    "VideoUnavailable": "The video is unavailable.",
    "AgeRestricted": "The video is age-restricted, so its transcript could not be read.",
    "RequestBlocked": "YouTube blocked the transcript request from this server's network (common on cloud hosting).",
    "IpBlocked": "YouTube blocked the transcript request from this server's network (common on cloud hosting).",
    "VideoUnplayable": "The video can't be played, so no transcript was available.",
}


def _fmt_duration(seconds) -> str:
    try:
        s = int(seconds)
    except (TypeError, ValueError):
        return ""
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _parse_watch_page(page_html: str, info: dict) -> None:
    soup = BeautifulSoup(page_html, "html.parser")

    def meta(attr, name):
        tag = soup.find("meta", attrs={attr: name})
        return (tag.get("content") or "").strip() if tag else ""

    if not info["title"]:
        info["title"] = meta("property", "og:title")
    desc = ""
    m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', page_html)
    if m:
        try:
            desc = json.loads('"' + m.group(1) + '"')
        except ValueError:
            desc = ""
    info["description"] = (desc or meta("property", "og:description")).strip()
    if not info["channel"]:
        m = re.search(r'"ownerChannelName":"((?:[^"\\]|\\.)*)"', page_html)
        if m:
            try:
                info["channel"] = json.loads('"' + m.group(1) + '"')
            except ValueError:
                pass
    m = re.search(r'"lengthSeconds":"(\d+)"', page_html)
    if m:
        info["duration"] = _fmt_duration(m.group(1))
    info["published"] = meta("itemprop", "uploadDate")[:10] or meta("itemprop", "datePublished")[:10]
    kw = meta("name", "keywords")
    info["keywords"] = [k.strip() for k in kw.split(",") if k.strip()][:15]


def _fetch_transcript(video_id: str):
    """Return (text, language, error_message)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except Exception:
        return "", "", "The transcript library is not installed on this server."
    try:
        if hasattr(YouTubeTranscriptApi, "list_transcripts"):  # 0.x API
            tlist = YouTubeTranscriptApi.list_transcripts(video_id)
        else:  # 1.x API
            tlist = YouTubeTranscriptApi().list(video_id)
        try:
            tr = tlist.find_transcript(PREFERRED_LANGS)
        except Exception:
            tr = next(iter(tlist))
        fetched = tr.fetch()
        lines = [(s["text"] if isinstance(s, dict) else s.text) for s in fetched]
        text = re.sub(r"\s+", " ", " ".join(lines)).strip()
        return text[:MAX_TRANSCRIPT_CHARS], getattr(tr, "language_code", ""), ""
    except StopIteration:
        return "", "", "No transcript is available for this video."
    except Exception as exc:
        name = type(exc).__name__
        return "", "", _TRANSCRIPT_ERRORS.get(name, f"The transcript could not be retrieved ({name}).")


def get_video_info(video_id: str) -> dict:
    if not _ID_RE.match(video_id or ""):
        raise FetchError("That doesn't look like a valid YouTube video link.", "invalid")
    info = {
        "video_id": video_id, "title": "", "channel": "", "description": "", "duration": "",
        "published": "", "keywords": [], "transcript": "", "transcript_lang": "", "limitations": [],
    }
    first_error: FetchError | None = None
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        oe = safe_fetch(
            f"https://www.youtube.com/oembed?url={quote(watch_url, safe='')}&format=json",
            max_bytes=200_000, headers={"Accept": "application/json"})
        data = json.loads(oe.content.decode("utf-8", "replace"))
        info["title"] = data.get("title", "")
        info["channel"] = data.get("author_name", "")
    except FetchError as exc:
        first_error = exc
    except ValueError:
        pass
    try:
        page = safe_fetch(watch_url, max_bytes=2_500_000)
        _parse_watch_page(page.content.decode("utf-8", "replace"), info)
    except FetchError:
        info["limitations"].append("The video page could not be read, so the description may be missing.")
    if not info["title"] and not info["description"]:
        if first_error and first_error.status in (401, 403, 404):
            raise FetchError(
                "This YouTube video is private, removed, age-restricted or unavailable, so it cannot be analyzed.",
                "blocked", first_error.status)
        raise first_error or FetchError("YouTube details could not be retrieved for this video.", "http")
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(_fetch_transcript, video_id)
        text, lang, err = future.result(timeout=25)
    except FutureTimeout:
        text, lang, err = "", "", "The transcript request timed out."
    finally:
        pool.shutdown(wait=False)
    info["transcript"], info["transcript_lang"] = text, lang
    if not text:
        info["limitations"].append(
            f"{err or 'No transcript was available.'} The analysis is therefore based only on the title and "
            "description and may not reflect what is actually said in the video.")
    return info

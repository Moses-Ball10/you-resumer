"""Fetching video ids, titles and transcripts from YouTube."""

import re

import httpx
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    IpBlocked,
    RequestBlocked,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
)

_ID_PATTERNS = [
    r"(?:v=|/v/|youtu\.be/|/embed/|/shorts/|/live/)([A-Za-z0-9_-]{11})",
    r"^([A-Za-z0-9_-]{11})$",
]


class VideoError(Exception):
    """A problem the user should see, with a stable code for the frontend."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def extract_video_id(url_or_id: str) -> str:
    text = url_or_id.strip()
    for pattern in _ID_PATTERNS:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    raise VideoError("invalid_url", "This does not look like a YouTube link.")


def fetch_title(video_id: str) -> str:
    try:
        r = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=10,
        )
        if r.status_code == 200:
            return r.json().get("title", "")
    except httpx.HTTPError:
        pass
    return ""


def _base_lang(code: str) -> str:
    return code.split("-")[0].lower()


def _pick_track(tracks: list):
    """Choose the caption track in the language actually spoken in the video.

    Videos like TED talks carry dozens of human-made translations, so "first manual
    track" can be a translation. YouTube auto-generates captions only in the spoken
    language, which tells us what that language is.
    """
    if not tracks:
        return None
    manual = [t for t in tracks if not t.is_generated]
    generated = [t for t in tracks if t.is_generated]
    if generated:
        spoken = _base_lang(generated[0].language_code)
        same_lang = [t for t in manual if _base_lang(t.language_code) == spoken]
        return same_lang[0] if same_lang else generated[0]
    if len(manual) == 1:
        return manual[0]
    # Several manual tracks and no hint of the spoken language: English is most likely the original.
    english = [t for t in manual if _base_lang(t.language_code) == "en"]
    return english[0] if english else manual[0]


def fetch_transcript(video_id: str) -> tuple[str, list[dict]]:
    """Return (language_code, segments) in the video's spoken language when possible."""
    api = YouTubeTranscriptApi()
    try:
        chosen = _pick_track(list(api.list(video_id)))
        if chosen is None:
            raise NoTranscriptFound(video_id, [], transcripts)
        fetched = chosen.fetch()
    except (TranscriptsDisabled, NoTranscriptFound):
        raise VideoError(
            "no_captions",
            "This video has no captions. Support for videos without captions is coming soon.",
        )
    except VideoUnavailable:
        raise VideoError("unavailable", "This video is unavailable or private.")
    except (RequestBlocked, IpBlocked):
        # YouTube refuses many requests from hosting providers' servers (it takes them for bots).
        raise VideoError(
            "blocked",
            "YouTube refused to give our server this video's captions. Paste the transcript instead.",
        )
    except VideoError:
        raise
    except Exception as e:  # network blocks, YouTube changes, etc.
        raise VideoError("fetch_failed", f"Could not read this video's transcript ({type(e).__name__}).")

    segments = [
        {"start": round(s.start, 2), "duration": round(s.duration, 2), "text": s.text.replace("\n", " ").strip()}
        for s in fetched.snippets
        if s.text.strip()
    ]
    if not segments:
        raise VideoError("no_captions", "This video's captions are empty.")
    return chosen.language_code, segments


_SCRIPTHAUL = "https://api.scripthaul.com"
# ScriptHaul's error classes that mean "not this video" rather than "the service had a problem".
_SCRIPTHAUL_FINAL = {"NoCaptions": "no_captions", "Unavailable": "unavailable", "NotFound": "unavailable"}


# ScriptHaul credits left, as last reported, and when (monotonic seconds).
_balance: dict = {"credits": None, "at": 0.0}


def _remember_balance(value) -> None:
    import time

    try:
        _balance.update(credits=int(value), at=time.monotonic())
    except (TypeError, ValueError):
        pass


def _scripthaul_key() -> str:
    from .config import settings

    # Keys pasted into a dashboard often carry a trailing newline or space, which headers refuse.
    return "".join(settings.scripthaul_api_key.split())


def transcript_source() -> dict:
    """Where new videos' transcripts come from, and ScriptHaul's credits left (free to ask)."""
    import time

    key = _scripthaul_key()
    if not key:
        return {"provider": "youtube", "credits": None}
    if _balance["credits"] is None or time.monotonic() - _balance["at"] > 60:
        try:
            r = httpx.get(f"{_SCRIPTHAUL}/v1/account", headers={"Authorization": f"Bearer {key}"}, timeout=10)
            if r.status_code == 200:
                _remember_balance(((r.json().get("credits") or {}).get("available")))
        except (httpx.HTTPError, ValueError):
            pass
    return {"provider": "scripthaul", "credits": _balance["credits"]}


def fetch_transcript_scripthaul(video_id: str, api_key: str) -> tuple[str, list[dict]]:
    """(language_code, segments) from ScriptHaul, which fetches captions from YouTube for us.

    One credit per video it has not delivered before; repeats come from its cache for free.
    """
    import time

    headers = {"Authorization": f"Bearer {api_key}"}
    params = {"video_id": video_id, "format": "json"}
    url = f"{_SCRIPTHAUL}/v1/transcript"
    deadline = time.monotonic() + 90
    with httpx.Client(timeout=30, headers=headers) as client:
        while True:
            try:
                r = client.get(url, params=params)
            except httpx.HTTPError as e:
                raise VideoError("fetch_failed", f"Could not reach the transcript service ({type(e).__name__}).")
            data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code == 202 and data.get("poll_url"):
                # Still fetching on their side: ask again at the address they gave.
                if time.monotonic() > deadline:
                    raise VideoError("fetch_failed", "The transcript service took too long.")
                time.sleep(2)
                url, params = httpx.URL(_SCRIPTHAUL).join(data["poll_url"]), None
                continue
            break

    _remember_balance(r.headers.get("x-credits-balance"))
    if r.status_code != 200 or not data.get("ok"):
        kind = data.get("errorClass", "")
        if kind in _SCRIPTHAUL_FINAL:
            raise VideoError(_SCRIPTHAUL_FINAL[kind], data.get("message") or "This video has no captions.")
        raise VideoError("fetch_failed", f"Transcript service: {kind or r.status_code} {data.get('message', '')}".strip())

    cues = [c for c in data.get("cues", []) if str(c.get("text", "")).strip()]
    segments = []
    for i, c in enumerate(cues):
        start, end = float(c["start"]), float(c.get("end", c["start"]))
        # Auto-generated cues overlap (each starts before the previous one ends): stop at the next one.
        if i + 1 < len(cues):
            end = min(end, float(cues[i + 1]["start"])) if float(cues[i + 1]["start"]) > start else end
        segments.append(
            {"start": round(start, 2), "duration": round(max(end - start, 0), 2), "text": " ".join(str(c["text"]).split())}
        )
    if not segments:
        raise VideoError("no_captions", "This video's captions are empty.")
    language = (data.get("language") or {}).get("delivered") or "en"
    return language, segments


def get_transcript(video_id: str) -> tuple[str, list[dict]]:
    """ScriptHaul first when a key is set; if it fails for a reason other than the video itself,
    YouTube directly (which hosting servers are often refused)."""
    import logging

    key = _scripthaul_key()
    if key:
        try:
            return fetch_transcript_scripthaul(video_id, key)
        except VideoError as e:
            if e.code != "fetch_failed":
                raise
            logging.getLogger(__name__).warning("ScriptHaul failed for %s: %s", video_id, e.message)
    return fetch_transcript(video_id)

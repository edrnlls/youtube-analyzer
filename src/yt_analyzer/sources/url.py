import re
from urllib.parse import parse_qs, urlparse

from yt_analyzer.domain.errors import InvalidYouTubeUrlError

ALLOWED_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "www.youtube-nocookie.com",
        "youtu.be",
    }
)
PATH_PREFIXES = frozenset({"shorts", "live", "embed", "v"})
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
INVALID_URL_MSG = "URL do YouTube inválida ou não permitida."


def extract_video_id(url: object) -> str:
    if not isinstance(url, str):
        raise InvalidYouTubeUrlError(INVALID_URL_MSG)

    raw = url.strip()
    if not raw:
        raise InvalidYouTubeUrlError(INVALID_URL_MSG)

    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        has_credentials = bool(parsed.username or parsed.password)
        port = parsed.port
    except ValueError as exc:
        raise InvalidYouTubeUrlError(INVALID_URL_MSG) from exc

    if (
        parsed.scheme not in {"http", "https"}
        or host not in ALLOWED_HOSTS
        or has_credentials
        or port is not None
    ):
        raise InvalidYouTubeUrlError(INVALID_URL_MSG)

    segments = [s for s in parsed.path.split("/") if s]
    candidate: str | None = None

    if host == "youtu.be":
        if len(segments) == 1:
            candidate = segments[0]
    elif segments == ["watch"]:
        values = parse_qs(parsed.query, strict_parsing=False).get("v")
        if values and len(values) == 1:
            candidate = values[0]
    elif len(segments) == 2 and segments[0] in PATH_PREFIXES:
        candidate = segments[1]

    if candidate is None or not VIDEO_ID_RE.fullmatch(candidate):
        raise InvalidYouTubeUrlError(INVALID_URL_MSG)
    return candidate


def validate_youtube_url(url: object) -> tuple[str, str]:
    video_id = extract_video_id(url)
    return f"https://www.youtube.com/watch?v={video_id}", video_id

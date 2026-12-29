import asyncio
import html
import re
from collections.abc import Sequence
from typing import Any

import httpx
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
)

from yt_analyzer.domain.errors import VideoSourceError
from yt_analyzer.domain.models import TranscriptResult, TranscriptSegment

OEMBED_ENDPOINT = "https://www.youtube.com/oembed"
WHITESPACE_RE = re.compile(r"\s+")


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_transcript_segments(
    segments: Sequence[TranscriptSegment],
    *,
    max_chars: int,
    bucket_seconds: int = 30,
) -> tuple[str, bool]:
    """Agrupa falas em janelas temporais, remove repetições e corta por linha."""
    lines: list[str] = []
    current_bucket = -1
    current_parts: list[str] = []
    last_clean = ""

    def flush_bucket() -> None:
        if current_parts and current_bucket >= 0:
            stamp = format_timestamp(current_bucket * bucket_seconds)
            lines.append(f"[{stamp}] {' '.join(current_parts)}")

    for seg in segments:
        cleaned = WHITESPACE_RE.sub(" ", html.unescape(seg.text)).strip()
        if not cleaned or cleaned == last_clean:
            continue
        last_clean = cleaned

        bucket = int(seg.start_seconds // bucket_seconds)
        if bucket != current_bucket:
            flush_bucket()
            current_bucket = bucket
            current_parts = [cleaned]
        else:
            current_parts.append(cleaned)

    flush_bucket()

    if not lines:
        return "", False

    output_lines: list[str] = []
    total_len = 0
    truncated = False

    for line in lines:
        separator = 1 if output_lines else 0
        if total_len + separator + len(line) > max_chars:
            truncated = True
            break
        output_lines.append(line)
        total_len += separator + len(line)

    if not output_lines and lines:
        return lines[0][:max_chars], True

    return "\n".join(output_lines), truncated


def _pick_best_transcript(transcript_list: Any, preferred_languages: Sequence[str]) -> Any:
    available = list(transcript_list)
    if not available:
        return None

    prefixes = [lang.lower().split("-")[0] for lang in preferred_languages]
    exact_prefs = [lang.lower() for lang in preferred_languages]

    def rank(item: Any) -> tuple[int, int, int]:
        code = str(getattr(item, "language_code", "")).lower()
        base = code.split("-")[0]
        is_auto = 1 if getattr(item, "is_generated", False) else 0

        if code in exact_prefs:
            lang_rank = exact_prefs.index(code)
            match_tier = 0
        elif base in prefixes:
            lang_rank = prefixes.index(base)
            match_tier = 1
        else:
            lang_rank = len(prefixes)
            match_tier = 2

        return (is_auto, match_tier, lang_rank)

    return min(available, key=rank)


class OEmbedMetadataProvider:
    def __init__(self, *, timeout_seconds: float = 10.0) -> None:
        self._timeout = timeout_seconds

    async def fetch_oembed(self, canonical_url: str) -> tuple[str, str, str | None]:
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.get(
                    OEMBED_ENDPOINT,
                    params={"url": canonical_url, "format": "json"},
                )
        except httpx.HTTPError as exc:
            raise VideoSourceError(f"Falha de rede ao consultar metadados do vídeo: {exc}") from exc

        if response.status_code == 404:
            raise VideoSourceError("Vídeo não encontrado, privado ou removido.")
        if response.status_code in {401, 403}:
            return "Título indisponível", "Autor indisponível", None
        if response.status_code >= 400:
            raise VideoSourceError(
                f"Erro ao obter metadados via oEmbed (HTTP {response.status_code})."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise VideoSourceError("Resposta oEmbed inválida recebida do YouTube.") from exc

        if not isinstance(data, dict):
            raise VideoSourceError("Resposta oEmbed inválida recebida do YouTube.")

        title = str(data.get("title") or "").strip() or "Título indisponível"
        author = str(data.get("author_name") or "").strip() or "Autor indisponível"
        thumb_raw = data.get("thumbnail_url")
        thumbnail = str(thumb_raw).strip() if thumb_raw else None
        return title, author, thumbnail


class YouTubeTranscriptProvider:
    def __init__(self, *, max_chars: int = 150_000) -> None:
        self._max_chars = max_chars

    def _fetch_sync(
        self,
        video_id: str,
        preferred_languages: Sequence[str],
    ) -> TranscriptResult | None:
        api = YouTubeTranscriptApi()
        try:
            transcript_list = api.list(video_id)
        except VideoUnavailable as exc:
            raise VideoSourceError("Vídeo indisponível ou privado no YouTube.") from exc
        except (TranscriptsDisabled, NoTranscriptFound, CouldNotRetrieveTranscript):
            return None

        chosen = _pick_best_transcript(transcript_list, preferred_languages)
        if chosen is None:
            return None

        try:
            fetched = chosen.fetch()
        except CouldNotRetrieveTranscript:
            return None

        segments = [
            TranscriptSegment(
                text=str(getattr(snippet, "text", "")),
                start_seconds=float(getattr(snippet, "start", 0.0)),
            )
            for snippet in fetched
        ]
        formatted, truncated = format_transcript_segments(segments, max_chars=self._max_chars)
        if not formatted:
            return None

        return TranscriptResult(
            text=formatted,
            language=str(getattr(chosen, "language_code", "unknown")),
            is_auto_generated=bool(getattr(chosen, "is_generated", False)),
            truncated=truncated,
        )

    async def fetch_transcript(
        self,
        video_id: str,
        preferred_languages: Sequence[str],
    ) -> TranscriptResult | None:
        return await asyncio.to_thread(self._fetch_sync, video_id, preferred_languages)

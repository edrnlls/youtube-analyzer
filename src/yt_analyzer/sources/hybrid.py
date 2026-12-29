import asyncio
from collections.abc import Sequence

from yt_analyzer.domain.errors import VideoSourceError
from yt_analyzer.domain.models import AnalysisMode, VideoSourceData
from yt_analyzer.domain.ports import MetadataProvider, TranscriptProvider
from yt_analyzer.sources.url import validate_youtube_url


class HybridSourceResolver:
    def __init__(
        self,
        metadata_provider: MetadataProvider,
        transcript_provider: TranscriptProvider,
    ) -> None:
        self._metadata = metadata_provider
        self._transcripts = transcript_provider

    async def resolve(
        self,
        url: str,
        *,
        mode: AnalysisMode,
        preferred_languages: Sequence[str],
    ) -> VideoSourceData:
        canonical_url, video_id = validate_youtube_url(url)

        if mode == AnalysisMode.MULTIMODAL:
            title, author, thumb = await self._metadata.fetch_oembed(canonical_url)
            return VideoSourceData(
                video_id=video_id,
                canonical_url=canonical_url,
                title=title,
                author=author,
                thumbnail_url=thumb,
                strategy="multimodal_uri",
            )

        (title, author, thumb), transcript = await asyncio.gather(
            self._metadata.fetch_oembed(canonical_url),
            self._transcripts.fetch_transcript(video_id, preferred_languages),
        )

        if transcript is not None:
            return VideoSourceData(
                video_id=video_id,
                canonical_url=canonical_url,
                title=title,
                author=author,
                thumbnail_url=thumb,
                transcript_text=transcript.text,
                transcript_language=transcript.language,
                transcript_is_auto=transcript.is_auto_generated,
                transcript_truncated=transcript.truncated,
                strategy="transcript",
            )

        if mode == AnalysisMode.TRANSCRIPT:
            raise VideoSourceError(
                "Nenhuma legenda disponível para o vídeo no modo 'transcript'. "
                "Use '--mode auto' ou '--mode multimodal'."
            )

        return VideoSourceData(
            video_id=video_id,
            canonical_url=canonical_url,
            title=title,
            author=author,
            thumbnail_url=thumb,
            strategy="multimodal_uri",
        )

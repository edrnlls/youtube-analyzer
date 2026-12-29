from collections.abc import Sequence
from typing import Protocol

from yt_analyzer.domain.models import (
    AnalysisPayload,
    AnalysisPreset,
    ThinkingDepth,
    TokenUsage,
    TranscriptResult,
    VideoAnalysis,
    VideoSourceData,
)


class MetadataProvider(Protocol):
    async def fetch_oembed(self, canonical_url: str) -> tuple[str, str, str | None]:
        """Retorna (title, author, thumbnail_url)."""
        ...


class TranscriptProvider(Protocol):
    async def fetch_transcript(
        self,
        video_id: str,
        preferred_languages: Sequence[str],
    ) -> TranscriptResult | None:
        """Retorna a melhor transcrição disponível ou None se indisponível."""
        ...


class VideoAnalyzer(Protocol):
    async def analyze(
        self,
        source: VideoSourceData,
        *,
        preset: AnalysisPreset,
        thinking_level: ThinkingDepth,
    ) -> tuple[AnalysisPayload, TokenUsage, str]:
        """Executa a análise e retorna (payload, token_usage, resolved_model)."""
        ...


class AnalysisCache(Protocol):
    def get(self, key: str) -> VideoAnalysis | None: ...

    def set(self, key: str, analysis: VideoAnalysis) -> None: ...
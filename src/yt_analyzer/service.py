import asyncio
import time
from collections.abc import Sequence

from yt_analyzer.cache.sqlite import SqliteAnalysisCache, build_cache_key
from yt_analyzer.config import Settings
from yt_analyzer.domain.models import (
    AnalysisMode,
    AnalysisPreset,
    ExecutionMetadata,
    ThinkingDepth,
    VideoAnalysis,
)
from yt_analyzer.domain.ports import AnalysisCache, VideoAnalyzer
from yt_analyzer.llm.gemini import GeminiVideoAnalyzer, build_genai_client
from yt_analyzer.sources.hybrid import HybridSourceResolver
from yt_analyzer.sources.url import validate_youtube_url
from yt_analyzer.sources.youtube import OEmbedMetadataProvider, YouTubeTranscriptProvider


class AnalyzerService:
    def __init__(
        self,
        *,
        resolver: HybridSourceResolver,
        analyzer: VideoAnalyzer,
        model_name: str,
        cache: AnalysisCache | None = None,
    ) -> None:
        self._resolver = resolver
        self._analyzer = analyzer
        self._model_name = model_name
        self._cache = cache

    async def analyze_url(
        self,
        url: str,
        *,
        mode: AnalysisMode = AnalysisMode.AUTO,
        preset: AnalysisPreset = AnalysisPreset.GENERAL,
        thinking_level: ThinkingDepth = ThinkingDepth.MINIMAL,
        preferred_languages: Sequence[str] = ("pt", "pt-BR", "en"),
        use_cache: bool = True,
    ) -> VideoAnalysis:
        _, video_id = validate_youtube_url(url)
        cache_key = build_cache_key(
            video_id=video_id,
            mode=mode,
            preset=preset,
            thinking_level=thinking_level,
            model=self._model_name,
            preferred_languages=preferred_languages,
        )

        if use_cache and self._cache is not None:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

        started = time.perf_counter()
        source = await self._resolver.resolve(
            url,
            mode=mode,
            preferred_languages=preferred_languages,
        )
        payload, usage, resolved_model = await self._analyzer.analyze(
            source,
            preset=preset,
            thinking_level=thinking_level,
        )
        latency_ms = max(0, int((time.perf_counter() - started) * 1000))

        analysis = VideoAnalysis(
            video_id=source.video_id,
            url=source.canonical_url,
            title=source.title,
            author=source.author,
            transcript_language=source.transcript_language,
            transcript_truncated=source.transcript_truncated,
            summary=payload.summary,
            topics=payload.topics,
            insights=payload.insights,
            action_items=payload.action_items,
            conclusion=payload.conclusion,
            limitations=payload.limitations,
            execution=ExecutionMetadata(
                model=resolved_model,
                strategy=source.strategy,
                preset=preset,
                thinking_level=thinking_level,
                cached=False,
                latency_ms=latency_ms,
                usage=usage,
            ),
        )

        if use_cache and self._cache is not None:
            self._cache.set(cache_key, analysis)

        return analysis

    async def analyze_batch(
        self,
        urls: Sequence[str],
        *,
        mode: AnalysisMode = AnalysisMode.AUTO,
        preset: AnalysisPreset = AnalysisPreset.GENERAL,
        thinking_level: ThinkingDepth = ThinkingDepth.MINIMAL,
        preferred_languages: Sequence[str] = ("pt", "pt-BR", "en"),
        use_cache: bool = True,
        max_concurrency: int = 4,
    ) -> list[VideoAnalysis]:
        semaphore = asyncio.Semaphore(max_concurrency)
        results: list[VideoAnalysis | None] = [None] * len(urls)

        async def _worker(index: int, target_url: str) -> None:
            async with semaphore:
                results[index] = await self.analyze_url(
                    target_url,
                    mode=mode,
                    preset=preset,
                    thinking_level=thinking_level,
                    preferred_languages=preferred_languages,
                    use_cache=use_cache,
                )

        async with asyncio.TaskGroup() as group:
            for idx, target in enumerate(urls):
                group.create_task(_worker(idx, target))

        return [item for item in results if item is not None]


def create_default_service(
    settings: Settings | None = None,
    *,
    model_override: str | None = None,
) -> AnalyzerService:
    cfg = settings or Settings()
    model = (model_override or cfg.model).strip() or "gemini-3.5-flash-lite"
    client = build_genai_client(
        api_key=cfg.resolve_api_key(),
        timeout_seconds=cfg.http_timeout_seconds,
        retry_attempts=cfg.retry_attempts,
    )
    resolver = HybridSourceResolver(
        metadata_provider=OEmbedMetadataProvider(timeout_seconds=10.0),
        transcript_provider=YouTubeTranscriptProvider(max_chars=cfg.max_transcript_chars),
    )
    analyzer = GeminiVideoAnalyzer(client=client, model=model)
    cache = (
        SqliteAnalysisCache(
            cfg.cache_dir / "cache.db",
            ttl_seconds=cfg.cache_ttl_seconds,
        )
        if cfg.cache_enabled
        else None
    )
    return AnalyzerService(
        resolver=resolver,
        analyzer=analyzer,
        model_name=model,
        cache=cache,
    )
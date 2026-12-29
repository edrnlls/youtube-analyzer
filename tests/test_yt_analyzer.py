import json
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from google.genai.errors import APIError

from yt_analyzer.cache.sqlite import SqliteAnalysisCache, build_cache_key
from yt_analyzer.cli import main as cli_main
from yt_analyzer.config import Settings
from yt_analyzer.domain.errors import (
    ConfigurationError,
    InvalidYouTubeUrlError,
    VideoAnalysisError,
    VideoSourceError,
)
from yt_analyzer.domain.models import (
    AnalysisMode,
    AnalysisPayload,
    AnalysisPreset,
    ThinkingDepth,
    TimestampedTopic,
    TokenUsage,
    TranscriptResult,
    TranscriptSegment,
    VideoSourceData,
)
from yt_analyzer.llm.gemini import GeminiVideoAnalyzer
from yt_analyzer.service import AnalyzerService
from yt_analyzer.sources.hybrid import HybridSourceResolver
from yt_analyzer.sources.url import extract_video_id, validate_youtube_url
from yt_analyzer.sources.youtube import format_transcript_segments


class FakeMetadataProvider:
    async def fetch_oembed(self, canonical_url: str) -> tuple[str, str, str | None]:
        return (
            "Título Real",
            "Canal Real",
            "https://img.youtube.com/vi/dQw4w9WgXcQ/0.jpg",
        )


class FakeTranscriptProvider:
    def __init__(self, result: TranscriptResult | None) -> None:
        self._result = result

    async def fetch_transcript(
        self,
        video_id: str,
        preferred_languages: Sequence[str],
    ) -> TranscriptResult | None:
        return self._result


class FakeVideoAnalyzer:
    def __init__(self) -> None:
        self.calls: list[VideoSourceData] = []

    async def analyze(
        self,
        source: VideoSourceData,
        *,
        preset: AnalysisPreset,
        thinking_level: ThinkingDepth,
    ) -> tuple[AnalysisPayload, TokenUsage, str]:
        self.calls.append(source)
        payload = AnalysisPayload(
            summary=f"Resumo ({source.strategy}) para {source.title}.",
            topics=[
                TimestampedTopic(
                    title="Abertura",
                    start_time="00:00",
                    summary="Contexto inicial.",
                )
            ],
            insights=["Insight prático"],
            action_items=["Testar fluxo"],
            conclusion="Conclusão clara.",
        )
        usage = TokenUsage(
            input_tokens=120,
            output_tokens=60,
            thinking_tokens=15,
            total_tokens=195,
        )
        return payload, usage, "gemini-3.5-flash-lite"


class _FakeAsyncModels:
    def __init__(self, outcome: Any) -> None:
        self._outcome = outcome

    async def generate_content(self, **kwargs: Any) -> Any:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


class FakeGenaiClient:
    def __init__(self, outcome: Any) -> None:
        self.aio = SimpleNamespace(models=_FakeAsyncModels(outcome))


@pytest.mark.parametrize(
    ("url", "expected_id"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://music.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ],
)
def test_url_validation_accepts_legitimate_formats(url: str, expected_id: str) -> None:
    canonical, vid = validate_youtube_url(url)
    assert vid == expected_id
    assert canonical == f"https://www.youtube.com/watch?v={expected_id}"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://evil.com/watch?v=dQw4w9WgXcQ",
        "http://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:8443/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=other123456",
        "javascript:alert(1)",
        "",
        None,
    ],
)
def test_url_validation_rejects_invalid_or_ambiguous_urls(bad_url: object) -> None:
    with pytest.raises(InvalidYouTubeUrlError):
        extract_video_id(bad_url)


def test_format_transcript_segments_preserves_angle_brackets_and_deduplicates() -> None:
    segments = [
        TranscriptSegment(text="Se x &lt; 10 e y &gt; 5", start_seconds=2.0),
        TranscriptSegment(text="Se x &lt; 10 e y &gt; 5", start_seconds=4.0),
        TranscriptSegment(text="Próximo ponto.", start_seconds=35.0),
    ]
    formatted, truncated = format_transcript_segments(segments, max_chars=500, bucket_seconds=30)
    assert truncated is False
    assert formatted == "[00:00] Se x < 10 e y > 5\n[00:30] Próximo ponto."


async def test_hybrid_service_uses_multimodal_fallback_and_caches(tmp_path: Path) -> None:
    resolver = HybridSourceResolver(
        metadata_provider=FakeMetadataProvider(),
        transcript_provider=FakeTranscriptProvider(None),
    )
    analyzer = FakeVideoAnalyzer()
    cache = SqliteAnalysisCache(tmp_path / "cache.db", ttl_seconds=3600)
    service = AnalyzerService(
        resolver=resolver,
        analyzer=analyzer,
        model_name="gemini-3.5-flash-lite",
        cache=cache,
    )

    first = await service.analyze_url("https://youtu.be/dQw4w9WgXcQ", mode=AnalysisMode.AUTO)
    second = await service.analyze_url("https://youtu.be/dQw4w9WgXcQ", mode=AnalysisMode.AUTO)

    assert first.execution.strategy == "multimodal_uri"
    assert first.execution.cached is False
    assert first.execution.usage.total_tokens == 195
    assert second.execution.cached is True
    assert len(analyzer.calls) == 1


async def test_transcript_mode_fails_explicitly_when_no_captions() -> None:
    resolver = HybridSourceResolver(
        metadata_provider=FakeMetadataProvider(),
        transcript_provider=FakeTranscriptProvider(None),
    )
    with pytest.raises(VideoSourceError, match="Nenhuma legenda disponível"):
        await resolver.resolve(
            "https://youtu.be/dQw4w9WgXcQ",
            mode=AnalysisMode.TRANSCRIPT,
            preferred_languages=("pt",),
        )


async def test_gemini_analyzer_handles_api_error() -> None:
    fake_error = APIError(code=500, response_json={"error": {"message": "Falha simulada"}})
    analyzer = GeminiVideoAnalyzer(
        client=FakeGenaiClient(fake_error),  # type: ignore[arg-type]
        model="gemini-3.5-flash-lite",
    )
    source = VideoSourceData(
        video_id="dQw4w9WgXcQ",
        canonical_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        strategy="transcript",
        transcript_text="[00:00] Olá",
    )
    with pytest.raises(VideoAnalysisError, match="Falha simulada"):
        await analyzer.analyze(
            source,
            preset=AnalysisPreset.GENERAL,
            thinking_level=ThinkingDepth.MINIMAL,
        )


def test_settings_requires_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    settings = Settings()
    with pytest.raises(ConfigurationError):
        settings.resolve_api_key()


def test_cache_key_changes_with_preset() -> None:
    k1 = build_cache_key(
        video_id="dQw4w9WgXcQ",
        mode=AnalysisMode.AUTO,
        preset=AnalysisPreset.GENERAL,
        thinking_level=ThinkingDepth.MINIMAL,
        model="gemini-3.5-flash-lite",
        preferred_languages=("pt",),
    )
    k2 = build_cache_key(
        video_id="dQw4w9WgXcQ",
        mode=AnalysisMode.AUTO,
        preset=AnalysisPreset.TECH,
        thinking_level=ThinkingDepth.MINIMAL,
        model="gemini-3.5-flash-lite",
        preferred_languages=("pt",),
    )
    assert k1 != k2


def test_cli_json_and_error_handling(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    resolver = HybridSourceResolver(
        metadata_provider=FakeMetadataProvider(),
        transcript_provider=FakeTranscriptProvider(
            TranscriptResult(text="[00:00] Olá mundo", language="pt", is_auto_generated=False)
        ),
    )
    fake_service = AnalyzerService(
        resolver=resolver,
        analyzer=FakeVideoAnalyzer(),
        model_name="gemini-3.5-flash-lite",
        cache=SqliteAnalysisCache(tmp_path / "cli.db"),
    )

    with patch("yt_analyzer.cli.create_default_service", return_value=fake_service):
        code_ok = cli_main(["--url", "https://youtu.be/dQw4w9WgXcQ", "--json"])

    assert code_ok == 0
    data = json.loads(capsys.readouterr().out)
    assert data["video_id"] == "dQw4w9WgXcQ"
    assert data["execution"]["strategy"] == "transcript"
    assert data["topics"][0]["start_time"] == "00:00"

    with patch("yt_analyzer.cli.create_default_service", return_value=fake_service):
        code_err = cli_main(["--url", "https://evil.com/watch?v=dQw4w9WgXcQ"])

    assert code_err == 1
    assert "Erro:" in capsys.readouterr().err
    

def test_cli_missing_file_returns_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "nao_existe.txt"
    code = cli_main(["--file", str(missing)])
    assert code == 1
    assert "Erro ao ler arquivo de URLs:" in capsys.readouterr().err

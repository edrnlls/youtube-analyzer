from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AnalysisMode(StrEnum):
    AUTO = "auto"
    TRANSCRIPT = "transcript"
    MULTIMODAL = "multimodal"


class AnalysisPreset(StrEnum):
    GENERAL = "general"
    TECH = "tech"
    STUDY = "study"
    PODCAST = "podcast"


class ThinkingDepth(StrEnum):
    MINIMAL = "minimal"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TimestampedTopic(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    title: str = Field(
        min_length=1,
        description="Título curto e claro da seção ou tópico abordado.",
    )
    start_time: str | None = Field(
        default=None,
        description="Timestamp aproximado no formato MM:SS ou HH:MM:SS, quando identificável.",
    )
    summary: str = Field(
        min_length=1,
        description="Resumo objetivo do que foi apresentado ou decidido neste trecho.",
    )


class TranscriptSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    text: str
    start_seconds: float = Field(ge=0.0)


class TranscriptResult(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    text: str = Field(min_length=1)
    language: str = Field(min_length=1)
    is_auto_generated: bool
    truncated: bool = False


class VideoSourceData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    video_id: str = Field(min_length=11, max_length=11)
    canonical_url: str = Field(min_length=1)
    title: str = Field(default="Título indisponível", min_length=1)
    author: str = Field(default="Autor indisponível", min_length=1)
    thumbnail_url: str | None = None
    transcript_text: str | None = None
    transcript_language: str | None = None
    transcript_is_auto: bool | None = None
    transcript_truncated: bool = False
    strategy: Literal["transcript", "multimodal_uri"]


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    thinking_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class ExecutionMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    model: str = Field(min_length=1)
    strategy: Literal["transcript", "multimodal_uri"]
    preset: AnalysisPreset
    thinking_level: ThinkingDepth
    cached: bool = False
    latency_ms: int = Field(ge=0)
    usage: TokenUsage = Field(default_factory=TokenUsage)


class AnalysisPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    summary: str = Field(
        min_length=1,
        description="Resumo executivo em português fiel ao conteúdo real do vídeo.",
    )
    topics: list[TimestampedTopic] = Field(
        default_factory=list,
        description="Principais tópicos em ordem cronológica, com timestamp quando disponível.",
    )
    insights: list[str] = Field(
        default_factory=list,
        description="Principais argumentos, lições aprendidas, trade-offs ou descobertas.",
    )
    action_items: list[str] = Field(
        default_factory=list,
        description="Passos práticos, recomendações acionáveis ou referências para estudo.",
    )
    conclusion: str | None = Field(
        default=None,
        description=(
            "Conclusão principal ou veredito do vídeo, ou null se não houver fechamento claro."
        ),
    )
    limitations: str | None = Field(
        default=None,
        description=(
            "Ressalvas relevantes (ex.: transcrição truncada, legenda automática "
            "ou dependência visual)."
        ),
    )


class VideoAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    video_id: str = Field(min_length=11, max_length=11)
    url: str = Field(min_length=1)
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    transcript_language: str | None = None
    transcript_truncated: bool = False
    summary: str = Field(min_length=1)
    topics: list[TimestampedTopic] = Field(default_factory=list)
    insights: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    conclusion: str | None = None
    limitations: str | None = None
    execution: ExecutionMetadata

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from yt_analyzer.domain.errors import ConfigurationError
from yt_analyzer.domain.models import AnalysisMode, AnalysisPreset, ThinkingDepth


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    google_api_key: SecretStr | None = Field(default=None, alias="GOOGLE_API_KEY")

    model: str = Field(default="gemini-3.5-flash-lite", alias="YT_ANALYZER_MODEL")
    mode: AnalysisMode = Field(default=AnalysisMode.AUTO, alias="YT_ANALYZER_MODE")
    preset: AnalysisPreset = Field(default=AnalysisPreset.GENERAL, alias="YT_ANALYZER_PRESET")
    thinking_level: ThinkingDepth = Field(
        default=ThinkingDepth.MINIMAL,
        alias="YT_ANALYZER_THINKING_LEVEL",
    )
    preferred_languages: tuple[str, ...] = ("pt", "pt-BR", "en")
    max_transcript_chars: int = Field(default=150_000, ge=1_000)
    http_timeout_seconds: float = Field(default=120.0, gt=0.0)
    retry_attempts: int = Field(default=3, ge=1, le=6)
    max_concurrency: int = Field(default=4, ge=1, le=16)

    cache_enabled: bool = Field(default=True, alias="YT_ANALYZER_CACHE_ENABLED")
    cache_dir: Path = Field(
        default_factory=lambda: Path.home() / ".cache" / "yt-analyzer",
        alias="YT_ANALYZER_CACHE_DIR",
    )
    cache_ttl_seconds: int = Field(
        default=7 * 24 * 3600,
        ge=0,
        alias="YT_ANALYZER_CACHE_TTL_SECONDS",
    )

    def resolve_api_key(self) -> str:
        for candidate in (self.gemini_api_key, self.google_api_key):
            if candidate is not None:
                value = candidate.get_secret_value().strip()
                if value:
                    return value
        raise ConfigurationError(
            "Defina GEMINI_API_KEY ou GOOGLE_API_KEY no ambiente ou no arquivo .env."
        )
import hashlib
import json
import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from yt_analyzer.domain.models import (
    AnalysisMode,
    AnalysisPreset,
    ThinkingDepth,
    VideoAnalysis,
)

SCHEMA_VERSION = "v2"


def build_cache_key(
    *,
    video_id: str,
    mode: AnalysisMode,
    preset: AnalysisPreset,
    thinking_level: ThinkingDepth,
    model: str,
    preferred_languages: Sequence[str],
) -> str:
    raw = json.dumps(
        {
            "schema": SCHEMA_VERSION,
            "video_id": video_id,
            "mode": mode.value,
            "preset": preset.value,
            "thinking": thinking_level.value,
            "model": model,
            "languages": list(preferred_languages),
        },
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class SqliteAnalysisCache:
    def __init__(self, db_path: Path, *, ttl_seconds: int = 7 * 24 * 3600) -> None:
        self._db_path = db_path
        self._ttl_seconds = ttl_seconds
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS analysis_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def get(self, key: str) -> VideoAnalysis | None:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, created_at FROM analysis_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None

            payload_json, created_at = row
            if self._ttl_seconds > 0 and (now - int(created_at)) > self._ttl_seconds:
                conn.execute("DELETE FROM analysis_cache WHERE cache_key = ?", (key,))
                return None

        try:
            cached = VideoAnalysis.model_validate_json(str(payload_json))
        except ValidationError:
            return None

        return cached.model_copy(
            update={"execution": cached.execution.model_copy(update={"cached": True})}
        )

    def set(self, key: str, analysis: VideoAnalysis) -> None:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO analysis_cache (cache_key, payload_json, created_at)
                VALUES (?, ?, ?)
                """,
                (key, analysis.model_dump_json(), now),
            )

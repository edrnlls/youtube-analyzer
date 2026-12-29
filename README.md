# yt-video-analyzer

Analisador híbrido de vídeos do YouTube (transcrição com timestamps + multimodal nativo) via Google Gemini.

## Instalação

    python3.15 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"
    cp .env.example .env   # preencha sua GEMINI_API_KEY

## Uso

    yt-analyzer --url "https://youtu.be/ID_DO_VIDEO"
    yt-analyzer --url "https://youtu.be/ID_DO_VIDEO" --json
    yt-analyzer --url "https://youtu.be/ID_DO_VIDEO" --markdown --preset tech

## Desenvolvimento

    ruff check . && mypy src tests && pytest
    
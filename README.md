# yt-video-analyzer

[![CI](https://github.com/edrnlls/youtube-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/edrnlls/youtube-analyzer/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Transforme vídeos do YouTube em resumos estruturados em português, com timestamps para conferência, direto do terminal ou do seu código Python.

Usa a legenda quando ela existe e envia o vídeo ao **Google Gemini** quando não existe.

<!-- Grave a demo, salve em docs/demo.gif e remova este comentário:
![Demo](docs/demo.gif)
-->

## Quickstart

Você precisa do [uv](https://docs.astral.sh/uv/) e de uma [chave da API do Gemini](https://aistudio.google.com/apikey).

```bash
uv tool install git+https://github.com/edrnlls/youtube-analyzer
export GEMINI_API_KEY="sua_chave"
yt-analyzer --url "https://youtu.be/ID_DO_VIDEO" --markdown
```

## Destaques

- **Saída tipada (Pydantic v2):** resumo, tópicos, insights, próximos passos, conclusão e ressalvas.
- **Perfis de análise:** `general`, `tech`, `study` e `podcast`.
- **Cache em SQLite:** não repete chamadas idênticas (validade padrão de 7 dias).
- **Lote assíncrono:** várias URLs em paralelo, com limite de concorrência.
- **Observabilidade:** latência, estratégia, cache e tokens (no `--json`).

## Como funciona

```mermaid
flowchart LR
    A[URL validada] --> B{Em cache?}
    B -- sim --> R[Resultado]
    B -- não --> C{Legenda disponível?}
    C -- sim --> T[Transcrição em blocos de 30 s]
    C -- não --> V[Vídeo em baixa resolução]
    T --> G[Gemini]
    V --> G
    G --> R
```

| Modo | Comportamento | Quando usar |
| :--- | :--- | :--- |
| `auto` (padrão) | Legenda primeiro; sem legenda, envia o vídeo | Uso geral |
| `transcript` | Só legenda; falha se não houver | Controlar custo |
| `multimodal` | Envia sempre o vídeo | Slides, código ou demonstrações na tela |

O modo `auto` não detecta conteúdo visual. Para isso, escolha `multimodal`.

## Uso

```bash
# Perfil técnico
yt-analyzer --url "https://youtu.be/ID_DO_VIDEO" --preset tech --markdown

# Analisar o que aparece na tela
yt-analyzer --url "https://youtu.be/ID_DO_VIDEO" --mode multimodal

# Mais raciocínio e idiomas de legenda preferidos
yt-analyzer --url "https://youtu.be/ID_DO_VIDEO" --thinking high --lang pt,en

# Lote a partir de um arquivo (uma URL por linha, # para comentários)
yt-analyzer --file videos.txt --json > resultados.json
```

Todas as opções: `yt-analyzer --help`.

### Como biblioteca

```python
import asyncio

from yt_analyzer import AnalysisPreset, create_default_service


async def main() -> None:
    service = create_default_service()
    result = await service.analyze_url(
        "https://youtu.be/ID_DO_VIDEO",
        preset=AnalysisPreset.TECH,
    )
    print(result.summary)
    for topic in result.topics:
        print(f"[{topic.start_time}] {topic.title}: {topic.summary}")


asyncio.run(main())
```

## Exemplo de saída

Trecho ilustrativo de `--markdown`:

```markdown
# Título do vídeo
**Autor:** Nome do canal | **URL:** https://www.youtube.com/watch?v=ID_DO_VIDEO

## Resumo
Síntese do conteúdo do vídeo...

## Tópicos
- `[00:00]` **Introdução**: contexto do problema...
- `[04:30]` **Arquitetura**: decisões e trade-offs...

## Insights
- Principal aprendizado...
```

## Configuração

Defina no ambiente ou em um arquivo `.env` na pasta onde o comando é executado.

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | obrigatória | Aceita também `GOOGLE_API_KEY` |
| `YT_ANALYZER_MODEL` | `gemini-3.5-flash-lite` | Modelo do Gemini |
| `YT_ANALYZER_MODE` | `auto` | `auto`, `transcript`, `multimodal` |
| `YT_ANALYZER_PRESET` | `general` | `general`, `tech`, `study`, `podcast` |
| `YT_ANALYZER_THINKING_LEVEL` | `minimal` | `minimal`, `low`, `medium`, `high` |
| `YT_ANALYZER_CACHE_ENABLED` | `true` | Liga ou desliga o cache |
| `YT_ANALYZER_CACHE_DIR` | `~/.cache/yt-analyzer` | Pasta do `cache.db` |
| `YT_ANALYZER_CACHE_TTL_SECONDS` | `604800` | Validade do cache em segundos (`0` não expira) |

As variáveis de modo, perfil e raciocínio valem para a CLI. Na biblioteca, passe os argumentos em `analyze_url`.

## Limitações

- **Legendas não oficiais:** dependem da `youtube-transcript-api`, que pode ser bloqueada, sobretudo em IPs de nuvem. No modo `auto`, isso leva ao multimodal, que tende a consumir mais tokens.
- **Timestamps:** são gerados pelo modelo e não são validados. Confira antes de citar.
- **Escolha da legenda:** uma legenda manual tem prioridade sobre uma automática, mesmo em outro idioma.
- **Vídeos longos:** a transcrição é cortada em 150 mil caracteres.
- **Vídeos privados ou removidos** não são suportados.
- **Lote:** uma falha interrompe o lote inteiro.

## Arquitetura

O domínio depende de contratos (`Protocol`), o que permite trocar provedores e testar com *fakes*.

```text
src/yt_analyzer/
├── cli.py        # Interface de linha de comando
├── service.py    # Caso de uso: cache, ingestão, LLM e lote
├── config.py     # Configuração (pydantic-settings)
├── domain/       # Modelos, erros e contratos
├── sources/      # Validação de URL, metadados e legendas
├── llm/          # Integração com o Gemini
└── cache/        # Cache SQLite
```

## Segurança

- **URLs:** só hosts do YouTube; credenciais e portas são rejeitadas e a URL é reconstruída antes do uso.
- **Prompt injection:** o modelo é instruído a tratar o conteúdo do vídeo como dado não confiável. Isso reduz o risco, mas não o elimina.
- **Chaves:** armazenadas como `SecretStr`; o `.env` não deve ser versionado.

## Desenvolvimento

```bash
git clone https://github.com/edrnlls/youtube-analyzer.git
cd youtube-analyzer
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env

ruff check . && mypy src tests && pytest
```

O CI roda lint, tipos e testes em Python 3.11, 3.12 e 3.13.

## Licença

[MIT](LICENSE)

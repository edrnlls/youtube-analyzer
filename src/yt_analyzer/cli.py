import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from yt_analyzer.config import Settings
from yt_analyzer.domain.errors import YtAnalyzerError
from yt_analyzer.domain.models import (
    AnalysisMode,
    AnalysisPreset,
    ThinkingDepth,
    VideoAnalysis,
)
from yt_analyzer.service import create_default_service

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yt-analyzer",
        description="Analisa vídeos do YouTube (transcrição + multimodal nativo) com Gemini.",
    )
    parser.add_argument(
        "--url",
        action="append",
        dest="urls",
        default=[],
        help="URL do vídeo do YouTube (pode ser repetida para análise em lote).",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Arquivo com uma URL por linha (use '-' para ler do stdin).",
    )
    parser.add_argument(
        "--mode",
        type=AnalysisMode,
        choices=list(AnalysisMode),
        default=None,
        help="Estratégia de ingestão: auto, transcript ou multimodal.",
    )
    parser.add_argument(
        "--preset",
        type=AnalysisPreset,
        choices=list(AnalysisPreset),
        default=None,
        help="Perfil de análise: general, tech, study ou podcast.",
    )
    parser.add_argument(
        "--thinking",
        type=ThinkingDepth,
        choices=list(ThinkingDepth),
        default=None,
        help="Nível de raciocínio do modelo: minimal, low, medium ou high.",
    )
    parser.add_argument(
        "--lang",
        default=None,
        help="Idiomas preferidos separados por vírgula (ex.: pt,pt-BR,en).",
    )
    parser.add_argument("--model", default=None, help="Modelo Gemini a utilizar.")
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Ignora e não grava cache local.",
    )

    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument(
        "--json",
        action="store_true",
        help="Imprime saída estruturada em JSON.",
    )
    output_group.add_argument(
        "--markdown",
        action="store_true",
        help="Imprime saída formatada em Markdown.",
    )

    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Exibe logs detalhados em stderr.",
    )
    return parser


def _collect_urls(args: argparse.Namespace) -> list[str]:
    urls = [u.strip() for u in args.urls if u.strip()]
    if args.file is not None:
        raw = sys.stdin.read() if str(args.file) == "-" else args.file.read_text(encoding="utf-8")
        urls.extend(
            cleaned
            for line in raw.splitlines()
            if (cleaned := line.strip()) and not cleaned.startswith("#")
        )
    return urls


def _format_markdown(item: VideoAnalysis) -> str:
    lines = [
        f"# {item.title}",
        f"**Autor:** {item.author} | **URL:** {item.url}",
        "",
        "## Resumo",
        item.summary,
    ]
    if item.topics:
        lines.extend(["", "## Tópicos"])
        for topic in item.topics:
            prefix = f"`[{topic.start_time}]` " if topic.start_time else ""
            lines.append(f"- {prefix}**{topic.title}**: {topic.summary}")
    if item.insights:
        lines.extend(["", "## Insights"])
        lines.extend(f"- {entry}" for entry in item.insights)
    if item.action_items:
        lines.extend(["", "## Ações / Próximos passos"])
        lines.extend(f"- {entry}" for entry in item.action_items)
    if item.conclusion:
        lines.extend(["", "## Conclusão", item.conclusion])
    if item.limitations:
        lines.extend(["", f"> **Ressalvas:** {item.limitations}"])

    meta = item.execution
    lines.extend(
        [
            "",
            f"*Modelo: `{meta.model}` | Estratégia: `{meta.strategy}` | "
            f"Cache: `{meta.cached}` | Latência: `{meta.latency_ms}ms`*",
        ]
    )
    return "\n".join(lines)


def _format_plain(item: VideoAnalysis) -> str:
    lines = [
        f"Título: {item.title}",
        f"Autor: {item.author}",
        f"URL: {item.url}",
        f"\nResumo:\n{item.summary}",
    ]
    if item.topics:
        lines.append("\nTópicos:")
        for topic in item.topics:
            prefix = f"[{topic.start_time}] " if topic.start_time else ""
            lines.append(f"- {prefix}{topic.title}: {topic.summary}")
    if item.insights:
        lines.append("\nInsights:")
        lines.extend(f"- {entry}" for entry in item.insights)
    if item.action_items:
        lines.append("\nPróximos passos:")
        lines.extend(f"- {entry}" for entry in item.action_items)
    if item.conclusion:
        lines.append(f"\nConclusão:\n{item.conclusion}")
    if item.limitations:
        lines.append(f"\nRessalvas: {item.limitations}")
    lines.append(
        f"\n[execução: model={item.execution.model}, strategy={item.execution.strategy}, "
        f"cached={item.execution.cached}, latency={item.execution.latency_ms}ms]"
    )
    return "\n".join(lines)


async def _run_async(args: argparse.Namespace, urls: list[str]) -> list[VideoAnalysis]:
    settings = Settings()
    service = create_default_service(settings, model_override=args.model)
    mode = args.mode or settings.mode
    preset = args.preset or settings.preset
    thinking = args.thinking or settings.thinking_level
    languages = (
        tuple(part.strip() for part in args.lang.split(",") if part.strip())
        if args.lang
        else settings.preferred_languages
    )

    return await service.analyze_batch(
        urls,
        mode=mode,
        preset=preset,
        thinking_level=thinking,
        preferred_languages=languages,
        use_cache=not args.no_cache,
        max_concurrency=settings.max_concurrency,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )

    try:
        urls = _collect_urls(args)
    except OSError as exc:
        print(f"Erro ao ler arquivo de URLs: {exc}", file=sys.stderr)
        return 1

    if not urls:
        parser.error("Informe ao menos uma URL via --url ou --file.")

    try:
        results = asyncio.run(_run_async(args, urls))
    except YtAnalyzerError as exc:
        logger.debug("Detalhes técnicos da falha", exc_info=exc)
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except ExceptionGroup as eg:
        for sub_exc in eg.exceptions:
            if not isinstance(sub_exc, YtAnalyzerError):
                raise
            logger.debug("Falha em item do lote", exc_info=sub_exc)
            print(f"Erro: {sub_exc}", file=sys.stderr)
        return 1

    if args.json:
        if len(results) == 1:
            print(results[0].model_dump_json(indent=2))
        else:
            payload = [item.model_dump(mode="json") for item in results]
            print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif args.markdown:
        print("\n\n---\n\n".join(_format_markdown(item) for item in results))
    else:
        print("\n\n====================\n\n".join(_format_plain(item) for item in results))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

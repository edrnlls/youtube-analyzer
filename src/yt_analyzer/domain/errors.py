class YtAnalyzerError(Exception):
    """Exceção base do pacote yt-analyzer."""


class ConfigurationError(YtAnalyzerError):
    """Configuração inválida ou credencial ausente."""


class InvalidYouTubeUrlError(YtAnalyzerError):
    """URL do YouTube inválida, ambígua ou fora da política permitida."""


class VideoSourceError(YtAnalyzerError):
    """Falha ao obter metadados ou transcrição do vídeo."""


class VideoAnalysisError(YtAnalyzerError):
    """Falha ao executar ou validar a análise via modelo."""
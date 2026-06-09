from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = BACKEND_ROOT.parent
PROJECT_ROOT = SRC_ROOT.parent
ENV_PATH = BACKEND_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API
    api_host: str = "127.0.0.1"  # 0.0.0.0 puede chocar con ghosts/Hyper-V en Windows
    api_port: int = 8000
    log_port: int = 8001
    metrics_port: int = 8002
    metrics_enabled: bool = True
    api_key: str = ""  # Si está vacía, los endpoints protegidos no exigen X-API-Key
    cors_origins: str = "http://localhost:3000,http://localhost:8000"  # CSV de orígenes permitidos

    # LLM
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "llama3.2"
    llm_api_key: str = ""
    llm_timeout: int = 60  # segundos
    llm_health_timeout: int = 5  # timeout corto para /api/health
    llm_max_retries: int = 3
    llm_retry_delay: float = 1.0
    allow_custom_system_prompt: bool = False

    # Workspace
    workspace_dir: str = "./workspace"
    max_agent_iterations: int = 10
    max_upload_mb: int = 25

    # Rate limiting
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 100  # requests
    rate_limit_period: int = 60  # segundos

    # Logging
    logs_dir: str = "./logs/back"
    frontend_logs_dir: str = "./logs/front"
    log_max_bytes: int = 10485760  # 10 MB
    log_backup_count: int = 5

    # MCP (Model Context Protocol)
    mcp_enabled: bool = True
    mcp_port: int = 3001
    mcp_transport: str = "stdio"  # "stdio" o "http"
    mcp_debug: bool = False

    # Calcula el tamaño máximo de carga en bytes a partir de configuración en MB
    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    # Obtiene o crea el directorio de logs del backend
    @property
    def logs_path(self) -> Path:
        return self._project_path(self.logs_dir)

    # Obtiene o crea el directorio de logs del frontend
    @property
    def frontend_logs_path(self) -> Path:
        return self._project_path(self.frontend_logs_dir)

    # Obtiene la ruta absoluta del workspace, lo crea si no existe
    @property
    def workspace_path(self) -> Path:
        return self._project_path(self.workspace_dir)

    def _project_path(self, value: str) -> Path:
        path = Path(value)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        path = path.resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def cors_origins_list(self) -> list[str]:
        """Parsea CORS origins desde CSV."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()

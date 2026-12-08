from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ParyatanDrishti AI"
    app_env: Literal["development", "test", "production"] = "development"
    app_version: str = "0.1.0"
    interactive_api_docs: bool = False
    api_prefix: str = "/api/v1"
    officer_mode: bool = False
    officer_ack_days: int = Field(2, ge=1, le=30)
    telegram_delivery_enabled: bool = False
    telegram_transport_mock: bool = False
    telegram_bot_token: SecretStr | None = None
    backend_host: str = "127.0.0.1"
    backend_port: int = Field(8000, ge=1, le=65535)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    review_date: date = date(2026, 11, 24)
    risk_window_days: int = Field(14, ge=0, le=3650)
    storage_root: Path = Path("storage")
    database_url: str | None = None
    chroma_persist_directory: Path | None = None
    document_storage_directory: Path | None = None
    report_storage_directory: Path | None = None
    model_cache_directory: Path | None = None
    ollama_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434")
    ollama_model: Literal["qwen2.5:7b", "qwen2.5:3b"] = "qwen2.5:7b"
    ollama_fallback_model: Literal["qwen2.5:3b"] = "qwen2.5:3b"
    llm_provider: Literal["auto", "openai", "ollama"] = "auto"
    openai_api_key: SecretStr | None = None
    openai_base_url: AnyHttpUrl = AnyHttpUrl("https://api.openai.com/v1")
    openai_model: str = Field("gpt-4o-mini", min_length=1, max_length=120)
    openai_timeout_seconds: float = Field(60.0, gt=0, allow_inf_nan=False)
    agent_max_steps: int = Field(6, ge=1, le=8)
    agent_auto_triage_on_publish: bool = True
    auto_warmup_on_startup: bool = True
    llm_auto_fallback: bool = False
    llm_context_length: int = Field(4096, gt=0, le=4096)
    llm_max_output_tokens: int = Field(384, gt=0)
    llm_temperature: float = Field(0, ge=0, allow_inf_nan=False)
    llm_keep_alive: str = Field("15m", pattern=r"^[1-9][0-9]{0,4}(s|m|h)$")
    llm_max_concurrent_requests: int = Field(1, ge=1, le=1)
    llm_request_timeout_seconds: float = Field(180, gt=0, allow_inf_nan=False)
    llm_connection_timeout_seconds: float = Field(5, gt=0, allow_inf_nan=False)
    llm_queue_timeout_seconds: float = Field(30, gt=0, allow_inf_nan=False)
    llm_max_total_request_seconds: float = Field(240, gt=0, allow_inf_nan=False)
    embedding_model: Literal["BAAI/bge-small-en-v1.5"] = "BAAI/bge-small-en-v1.5"
    embedding_device: Literal["cpu"] = "cpu"
    embedding_batch_size: int = Field(16, gt=0)
    embedding_dimension: int = Field(384, ge=384, le=384)
    embedding_normalize: bool = True
    chunk_max_tokens: int = Field(256, ge=8, le=512)
    chunk_overlap_tokens: int = Field(40, ge=0)
    chunking_version: Literal["1"] = "1"
    chroma_collection_name: str = "inspection_evidence_v1"
    chroma_distance_metric: Literal["cosine"] = "cosine"
    retrieval_top_k: int = Field(5, gt=0)
    retrieval_max_top_k: int = Field(20, gt=0, le=20)
    max_tool_calls: int = Field(4, gt=0, le=4)
    assistant_max_llm_calls: int = Field(4, ge=1, le=4)
    assistant_max_planner_output_tokens: int = Field(192, ge=1, le=384)
    assistant_request_timeout_seconds: float = Field(90, gt=0, allow_inf_nan=False)
    assistant_cold_start_timeout_seconds: float = Field(180, gt=0, allow_inf_nan=False)
    mcp_tool_timeout_seconds: float = Field(30, gt=0, allow_inf_nan=False)
    mcp_cold_search_timeout_seconds: float = Field(120, gt=0, allow_inf_nan=False)
    mcp_session_init_timeout_seconds: float = Field(30, gt=0, allow_inf_nan=False)
    mcp_max_query_chars: int = Field(1000, ge=1, le=4000)
    mcp_default_page_size: int = Field(10, ge=1, le=50)
    mcp_max_page_size: int = Field(50, ge=1, le=50)
    mcp_max_response_bytes: int = Field(32768, ge=2048)
    max_validation_retries: int = Field(1, ge=0, le=1)
    backend_workers: int = Field(1, ge=1, le=1)
    local_operator_token: SecretStr | None = Field(default=None, min_length=16)
    upload_max_bytes: int = Field(8 * 1024 * 1024, gt=0, le=32 * 1024 * 1024)
    upload_max_pdfs: int = Field(4, ge=1, le=8)
    pdf_max_text_chars: int = Field(250000, ge=1, le=1000000)
    processing_queue_limit: int = Field(8, ge=1, le=32)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @model_validator(mode="after")
    def validate_inference_configuration(self):
        if self.llm_auto_fallback:
            raise ValueError("Automatic model fallback must remain disabled")
        if self.llm_max_output_tokens >= self.llm_context_length:
            raise ValueError("Output limit must leave room in the configured model context")
        if self.chunk_overlap_tokens >= self.chunk_max_tokens - 2 or self.retrieval_top_k > self.retrieval_max_top_k:
            raise ValueError("Invalid chunk overlap or retrieval limit")
        if not self.embedding_normalize:
            raise ValueError("Evidence embeddings must be normalized")
        if self.mcp_default_page_size > self.mcp_max_page_size:
            raise ValueError("Invalid MCP page size")
        return self

    @field_validator("api_prefix")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("API prefix must start with a slash and omit a trailing slash")
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            url = AnyHttpUrl(origin)
            if url.host not in {"localhost", "127.0.0.1", "[::1]"} or origin != str(url).rstrip("/"):
                raise ValueError("CORS origins must be exact local origins")
            if url.path != "/" or url.username or url.password or url.query or url.fragment:
                raise ValueError("CORS origins may only contain scheme, host and port")
        return origins

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_url(cls, url: AnyHttpUrl) -> AnyHttpUrl:
        if (
            url.host not in {"localhost", "127.0.0.1", "[::1]", "host.docker.internal"}
            or url.path != "/"
            or url.username or url.password or url.query or url.fragment
        ):
            raise ValueError("Ollama must use a local server origin")
        return url

    @property
    def sqlite_url(self) -> URL:
        if self.database_url is None:
            path = self.storage_root / "database" / "paryatandrishti.db"
            return URL.create("sqlite", database=str((ROOT / path).resolve()))
        url = make_url(self.database_url)
        if url.drivername not in {"sqlite", "sqlite+pysqlite"} or not url.database or url.query:
            raise ValueError("A file-backed SQLite database URL is required")
        if url.database == ":memory:" or url.host or url.username or url.password:
            raise ValueError("A file-backed SQLite database URL is required")
        return url.set(database=str((ROOT / url.database).resolve()))

    @property
    def storage_directories(self) -> tuple[Path, ...]:
        directories = (
            self.storage_root,
            self.chroma_persist_directory or self.storage_root / "vector_index",
            self.document_storage_directory or self.storage_root / "documents",
            self.report_storage_directory or self.storage_root / "reports",
            self.model_cache_directory or self.storage_root / "model_cache",
            Path(self.sqlite_url.database).parent,
        )
        return tuple((ROOT / directory).resolve() for directory in directories)

    @property
    def openai_api_key_value(self) -> str:
        raw = self.openai_api_key
        if raw is None:
            return ""
        return raw.get_secret_value().strip() if isinstance(raw, SecretStr) else str(raw).strip()

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key_value)

    @property
    def resolved_llm_provider(self) -> Literal["openai", "ollama"]:
        if self.llm_provider == "openai":
            return "openai"
        if self.llm_provider == "auto" and self.openai_configured:
            return "openai"
        return "ollama"

    @property
    def active_agent_model(self) -> str:
        return self.openai_model if self.resolved_llm_provider == "openai" else self.ollama_model

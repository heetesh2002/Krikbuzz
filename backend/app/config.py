"""Runtime configuration, read once from environment variables."""
import os


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


def _database_url() -> str:
    """Normalize Render-style postgres:// or postgresql:// URLs for asyncpg."""
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./krikbuzz.db").strip()
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://"):]
    return url


class Settings:
    database_url: str = _database_url()
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-secret-change-me")
    jwt_hours: int = int(os.getenv("JWT_HOURS", "72"))

    admin_email: str = os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "admin12345")

    # Demo simulator
    run_simulator: bool = _bool("RUN_SIMULATOR", True)  # only ONE instance should run it
    sim_interval: float = float(os.getenv("SIM_INTERVAL", "2.5"))  # seconds per delivery
    demo_overs: int = int(os.getenv("DEMO_OVERS", "10"))  # overs per innings in the demo

    # LLM (any OpenAI-compatible endpoint: Groq, Gemini, OpenRouter ...)
    llm_provider: str = os.getenv("LLM_PROVIDER", "groq").lower()
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "")
    llm_timeout: float = float(os.getenv("LLM_TIMEOUT", "4"))

    # Redis pub/sub for scaling the WebSocket hub across instances (optional)
    redis_url: str = os.getenv("REDIS_URL", "")

    # Chat
    chat_limit: int = int(os.getenv("CHAT_LIMIT", "5"))
    chat_window: float = float(os.getenv("CHAT_WINDOW", "10"))

    static_dir: str = os.getenv("STATIC_DIR", os.path.join(os.path.dirname(__file__), "..", "static"))


settings = Settings()

_DEFAULTS = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-20b"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash"),
    "openrouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.1-8b-instruct"),
}


def llm_endpoint() -> tuple[str, str]:
    base, model = _DEFAULTS.get(settings.llm_provider, _DEFAULTS["groq"])
    return settings.llm_base_url or base, settings.llm_model or model

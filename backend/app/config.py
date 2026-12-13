from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://docintel:docintel@localhost:5433/docintel"
    redis_url: str = "redis://localhost:6380/0"
    storage_dir: Path = Path("./data/uploads")
    max_upload_mb: int = 200
    api_key: str | None = None  # if set, every request must send X-API-Key

    # Auth. OAuth (a Claude subscription token from `claude setup-token`) is primary: when it is set,
    # every Claude call - extraction, vision fallback and the agent - goes through the Claude Agent SDK.
    # API-key mode is the fallback and uses the Messages API directly for extraction.
    llm_auth: Literal["auto", "oauth", "api_key"] = "auto"   # auto = OAuth if a token is set
    claude_code_oauth_token: str | None = None
    anthropic_api_key: str | None = None
    extraction_model: str = "claude-opus-5-5"
    extraction_effort: str = "low"
    agent_model: str = "claude-opus-5-5"
    agent_max_turns: int = 20
    agent_max_budget_usd: float = 1.0      # hard cap per agent run

    # Double extraction: a second, independent pass; fields where the passes disagree go to a referee agent.
    dual_extraction: bool = True
    second_pass_model: str = "claude-sonnet-5-5"
    referee_model: str = "claude-opus-5-5"
    llm_max_concurrency: int = 6           # Claude calls at once per worker process (each OAuth call is a subprocess)

    ocr_min_text_chars: int = 25        # below this a PDF page is treated as scanned
    ocr_low_confidence: float = 60.0    # tesseract mean conf below this -> vision fallback
    use_vision_fallback: bool = True

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    chunk_chars: int = 1500

    money_tolerance: float = 0.02       # allowed rounding difference in validation


@lru_cache
def get_settings() -> Settings:
    return Settings()

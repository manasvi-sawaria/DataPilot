"""All settings in one place. Values come from the environment or the .env file."""

import logging
from pathlib import Path

from dotenv import load_dotenv
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent / ".env"

# Puts .env values (e.g. GOOGLE_API_KEY) into os.environ so the Gemini client can find them.
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore", case_sensitive=False)

    # Postgres. The short names (host, port, ...) are the ones the original .env uses; DB_* also work.
    db_host: str = Field("localhost", validation_alias=AliasChoices("DB_HOST", "host"))
    db_port: int = Field(5432, validation_alias=AliasChoices("DB_PORT", "port"))
    db_user: str = Field("postgres", validation_alias=AliasChoices("DB_USER", "user"))
    db_password: str = Field("", validation_alias=AliasChoices("DB_PASSWORD", "password"))
    db_name: str = Field("postgres", validation_alias=AliasChoices("DB_NAME", "database"))
    db_sslmode: str = "prefer"  # Neon needs "require"

    # Read-only role the SQL agent connects as. No default, so it never falls back to the admin user.
    agent_db_user: str = ""
    agent_db_password: str = ""

    # Models per level (see utils/llm_pick.py)
    llm_model_low: str = "gemini-3.5-flash-lite"
    llm_model_medium: str = "gemini-3.5-flash"
    llm_model_high: str = "gemini-3.5-flash"
    llm_thinking: str = "low"  # Gemini thinking level; keep the same for baseline and final evals

    log_level: str = "WARNING"

    # Live demo switches. The defaults keep local behaviour unchanged.
    etl_enabled: bool = True  # ETL also needs Docker for its sandbox; without it, ETL is off
    access_code: str = ""     # if set, /query and /files need a matching X-Access-Code header
    block_pii: bool = False   # if true, the SQL guard blocks users.email, users.phone and SELECT * on users

    @property
    def db_config(self) -> dict:
        """Keyword arguments for psycopg2.connect() as the admin user."""
        return {
            "host": self.db_host,
            "port": self.db_port,
            "user": self.db_user,
            "password": self.db_password,
            "dbname": self.db_name,
            "sslmode": self.db_sslmode,
        }

    @property
    def agent_db_config(self) -> dict:
        """Keyword arguments for psycopg2.connect() as the SQL agent's read-only role."""
        if not self.agent_db_user:
            raise RuntimeError("Set AGENT_DB_USER and AGENT_DB_PASSWORD in .env (see .env.example).")
        return {**self.db_config, "user": self.agent_db_user, "password": self.agent_db_password}


settings = Settings()


def setup_logging(level: str | None = None) -> None:
    """Send logs to stderr so stdout stays free for the final answer."""
    logging.basicConfig(
        level=(level or settings.log_level).upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        force=True,
    )
    for noisy in ("httpx", "httpcore", "urllib3", "google_genai", "grpc"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

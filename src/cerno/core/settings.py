# SPDX-License-Identifier: AGPL-3.0-or-later
"""Application settings.

Every key is optional: with none set, Cerno runs on demo data + SEC EDGAR.
Values come from (highest priority first) environment variables, then `.env`.
Secrets are `SecretStr` so they never appear in reprs or logs.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOOPBACK_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})

# Env var names of provider credentials, used by `cerno doctor` to report what's configured
# (names only — values are never printed).
PROVIDER_KEY_FIELDS: dict[str, tuple[str, ...]] = {
    "sec_edgar": ("sec_user_agent",),
    "finnhub": ("finnhub_api_key",),
    "alpaca": ("alpaca_api_key_id", "alpaca_api_secret_key"),
    "fmp": ("fmp_api_key",),
    "tiingo": ("tiingo_api_key",),
    "polygon": ("polygon_api_key",),
    "alphavantage": ("alphavantage_api_key",),
    "twelvedata": ("twelvedata_api_key",),
    "fred": ("fred_api_key",),
    "marketaux": ("marketaux_api_key",),
    "reddit": ("reddit_client_id", "reddit_client_secret"),
    "anthropic": ("anthropic_api_key",),
    "openai": ("openai_api_key",),
}


def is_loopback(host: str) -> bool:
    if host in LOOPBACK_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class ConfigError(ValueError):
    """Raised for settings that would make the app unsafe or unusable."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Server -------------------------------------------------------------------------
    cerno_host: str = Field(default="127.0.0.1", description="Bind address.")
    cerno_port: int = Field(default=3000, ge=1, le=65535)
    cerno_password: SecretStr | None = Field(
        default=None, description="Required when binding to a non-loopback address."
    )
    cerno_data_dir: Path = Field(default_factory=lambda: Path.home() / ".cerno")
    cerno_web_dist: Path | None = Field(
        default=None, description="Override the directory of the built SPA."
    )
    cerno_telemetry: bool = False
    cerno_intraday_days: int = Field(
        default=30, ge=1, le=365, description="Days of 1-minute bars kept for watched symbols."
    )
    cerno_keyring: bool = Field(
        default=True,
        description=(
            "Keep the encryption key for keys saved in the app in the OS keychain. "
            "Off (or in a container) → `<data_dir>/secret.key` with 0600 permissions."
        ),
    )
    cerno_container: bool = Field(
        default=False,
        description=(
            "Set by the Docker image. The app must listen on 0.0.0.0 inside a container, so "
            "exposure is decided by the published port (compose publishes on 127.0.0.1)."
        ),
    )
    cerno_demo: bool = Field(
        default=False,
        description=(
            "Hosted public demo mode. Enables a read-only demo banner and skips the "
            "setup wizard prompt. Set CERNO_DEMO=true in fly.toml or docker-compose."
        ),
    )

    # --- Data providers (all optional) --------------------------------------------------
    sec_user_agent: str | None = Field(default=None, alias="CERNO_SEC_USER_AGENT")
    finnhub_api_key: SecretStr | None = None
    alpaca_api_key_id: SecretStr | None = None
    alpaca_api_secret_key: SecretStr | None = None
    fmp_api_key: SecretStr | None = None
    tiingo_api_key: SecretStr | None = None
    polygon_api_key: SecretStr | None = None
    alphavantage_api_key: SecretStr | None = None
    twelvedata_api_key: SecretStr | None = None
    fred_api_key: SecretStr | None = None
    marketaux_api_key: SecretStr | None = None
    reddit_client_id: SecretStr | None = None
    reddit_client_secret: SecretStr | None = None

    # --- LLM (optional) -----------------------------------------------------------------
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    ollama_base_url: str | None = None

    @model_validator(mode="after")
    def _require_password_off_loopback(self) -> Settings:
        if not self.cerno_container and not is_loopback(self.cerno_host) and not self.password:
            raise ConfigError(
                f"CERNO_HOST={self.cerno_host} exposes Cerno beyond this machine. "
                "Set CERNO_PASSWORD to protect it, or use CERNO_HOST=127.0.0.1."
            )
        return self

    @property
    def password(self) -> str | None:
        if self.cerno_password is None:
            return None
        value = self.cerno_password.get_secret_value()
        return value or None

    @property
    def data_dir(self) -> Path:
        return self.cerno_data_dir.expanduser().resolve()

    def configured_providers(self) -> list[str]:
        """Provider ids whose credentials are all set. Never returns key values."""
        configured: list[str] = []
        for provider, fields in PROVIDER_KEY_FIELDS.items():
            if all(getattr(self, f) for f in fields):
                configured.append(provider)
        return configured


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def describe_config_error(exc: Exception) -> str:
    """One readable line per problem, without pydantic's boilerplate."""
    if isinstance(exc, ValidationError):
        lines = []
        for err in exc.errors():
            location = ".".join(str(part) for part in err["loc"]).upper()
            message = str(err["msg"]).removeprefix("Value error, ")
            lines.append(f"{location}: {message}" if location else message)
        return "; ".join(lines)
    return str(exc)

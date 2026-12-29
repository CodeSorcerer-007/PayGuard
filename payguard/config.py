"""Configuration settings loaded from environment variables or .env."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    signer_mode: Literal["serial", "simulator"] = Field(default="simulator", alias="SIGNER_MODE")
    host: str = Field(default="127.0.0.1", alias="PG_HOST")
    port: int = Field(default=8000, alias="PG_PORT")
    data_dir: Path = Field(default=Path("data/default"), alias="PG_DATA_DIR")
    serial_port: str = Field(default="", alias="PG_SERIAL_PORT")
    serial_baud: int = Field(default=115200, alias="PG_SERIAL_BAUD")
    monitor_port: str = Field(default="", alias="PG_MONITOR_PORT")
    monitor_baud: int = Field(default=115200, alias="PG_MONITOR_BAUD")
    demo_mode: bool = Field(default=True, alias="PG_DEMO_MODE")
    environment: str = Field(default="demo", alias="PG_ENVIRONMENT")
    owner_id: str = Field(default="owner01", alias="PG_OWNER_ID")
    agent_id: str = Field(default="agent01", alias="PG_AGENT_ID")
    ollama_url: str = Field(default="", alias="PG_OLLAMA_URL")
    ollama_model: str = Field(default="", alias="PG_OLLAMA_MODEL")
    allowed_origins_raw: str = Field(default="", alias="PG_ALLOWED_ORIGINS")
    allowed_hosts_raw: str = Field(default="", alias="PG_ALLOWED_HOSTS")
    local_demo_bootstrap: bool = Field(default=True, alias="PG_LOCAL_DEMO_BOOTSTRAP")
    session_secret: str = Field(default="", alias="PG_SESSION_SECRET")
    web_dist_dir: Path = Field(default=Path("web/dist"), alias="PG_WEB_DIST_DIR")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "payguard.db"

    @property
    def keys_dir(self) -> Path:
        return self.data_dir / "keys"

    @property
    def trust_path(self) -> Path:
        return self.data_dir / "trusted-public.json"

    @property
    def checkpoint_path(self) -> Path:
        return self.data_dir / "checkpoint.json"

    @property
    def credentials_path(self) -> Path:
        return self.data_dir / "credentials.json"

    @property
    def mode_pins_path(self) -> Path:
        return self.data_dir / "mode_pins.json"

    @property
    def allowed_origins(self) -> list[str]:
        if self.allowed_origins_raw.strip():
            return [o.strip() for o in self.allowed_origins_raw.split(",") if o.strip()]
        return [
            f"http://127.0.0.1:{self.port}",
            f"http://localhost:{self.port}",
        ]

    @property
    def allowed_hosts(self) -> list[str]:
        if self.allowed_hosts_raw.strip():
            return [h.strip() for h in self.allowed_hosts_raw.split(",") if h.strip()]
        hosts = [
            f"127.0.0.1:{self.port}",
            f"localhost:{self.port}",
            "127.0.0.1",
            "localhost",
            "testserver",
        ]
        if self.host not in ("127.0.0.1", "localhost", "0.0.0.0"):
            hosts.append(self.host)
            hosts.append(f"{self.host}:{self.port}")
        return hosts


def load_settings(**overrides: object) -> Settings:
    return Settings(**overrides)  # type: ignore[arg-type]

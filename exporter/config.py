"""Environment-based configuration for the ZTE exporter."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv is optional; Docker Compose passes env vars directly
    load_dotenv = None


def _float_env(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if value <= minimum:
        raise ValueError(f"{name} must be greater than {minimum}, got {value}")
    return value


def _int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Config:
    router_host: str = "192.168.1.1"
    router_scheme: str = "http"
    router_port: int | None = None
    router_username: str = ""
    router_password: str = ""
    exporter_port: int = 9802
    poll_interval: float = 5.0
    http_timeout: float = 5.0
    request_chunk_size: int = 25
    max_retries: int = 3
    retry_backoff_base: float = 1.0
    retry_backoff_max: float = 30.0
    log_level: str = "INFO"
    extra_fields: tuple[str, ...] = field(default_factory=tuple)

    @property
    def base_url(self) -> str:
        host = self.router_host.strip()
        if "://" in host:
            parsed = urlparse(host)
            scheme = parsed.scheme or self.router_scheme
            hostname = parsed.hostname or host
            port = parsed.port or self.router_port
        else:
            scheme = self.router_scheme
            hostname = host
            port = self.router_port
        netloc = f"{hostname}:{port}" if port else hostname
        return f"{scheme}://{netloc}"

    @property
    def get_url(self) -> str:
        return f"{self.base_url}/goform/goform_get_cmd_process"

    @property
    def set_url(self) -> str:
        return f"{self.base_url}/goform/goform_set_cmd_process"

    @classmethod
    def from_env(cls) -> "Config":
        if load_dotenv is not None:
            load_dotenv()
        port = os.getenv("ROUTER_PORT")
        extra = os.getenv("EXTRA_ROUTER_FIELDS", "")
        return cls(
            router_host=os.getenv("ROUTER_HOST", "192.168.1.1"),
            router_scheme=os.getenv("ROUTER_SCHEME", "http"),
            router_port=int(port) if port else None,
            router_username=os.getenv("ROUTER_USERNAME", ""),
            router_password=os.getenv("ROUTER_PASSWORD", ""),
            exporter_port=_int_env("EXPORTER_PORT", 9802, 1),
            poll_interval=_float_env("POLL_INTERVAL", 5.0),
            http_timeout=_float_env("HTTP_TIMEOUT", 5.0),
            request_chunk_size=_int_env("REQUEST_CHUNK_SIZE", 25, 1),
            max_retries=_int_env("MAX_RETRIES", 3, 0),
            retry_backoff_base=_float_env("RETRY_BACKOFF_BASE", 1.0),
            retry_backoff_max=_float_env("RETRY_BACKOFF_MAX", 30.0, 0.0),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            extra_fields=tuple(f.strip() for f in extra.split(",") if f.strip()),
        )

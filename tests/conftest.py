"""Shared test helpers with mocked HTTP responses."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests

from exporter.config import Config

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_response(payload: Any = None, status_code: int = 200, text: str | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    response.url = "http://192.168.1.1/goform/goform_get_cmd_process"
    if text is not None:
        response._content = text.encode("utf-8")
    elif payload is not None:
        response._content = json.dumps(payload).encode("utf-8")
    else:
        response._content = b"{}"
    return response


def make_config(**overrides: Any) -> Config:
    defaults: dict[str, Any] = {
        "router_host": "192.168.1.1",
        "router_username": "admin",
        "router_password": "secret-password",
        "poll_interval": 0.01,
        "http_timeout": 1.0,
        "request_chunk_size": 25,
        "max_retries": 2,
        "retry_backoff_base": 0.01,
        "retry_backoff_max": 0.02,
    }
    defaults.update(overrides)
    return Config(**defaults)

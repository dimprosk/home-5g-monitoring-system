"""Read-only HTTP client for the ZTE MC888A Ultra goform API."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

import requests

from exporter.authentication import build_login_payload, is_session_indicator, parse_login_result
from exporter.config import Config
from exporter.logging_config import get_logger

logger = get_logger(__name__)

# Session and firmware sentinels appended to the first grouped request.
SESSION_SENTINELS = ("user_ip_addr", "loginfo")


class ZTEClientError(Exception):
    """Base error for router communication."""


class ZTEConnectionError(ZTEClientError):
    """Router unreachable, timed out, or returned an HTTP error."""


class ZTEAuthError(ZTEClientError):
    """Authentication failed or a session challenge was unavailable."""

    def __init__(self, reason: str, message: str | None = None) -> None:
        self.reason = reason
        super().__init__(message or reason)


class ZTEAPIError(ZTEClientError):
    """Router returned a malformed or non-JSON response."""


def _normalize_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


class ZTEClient:
    """Persistent-session, read-only client with re-authentication support."""

    def __init__(
        self,
        config: Config,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self._sleep = sleep
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "Referer": f"{config.base_url}/",
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "User-Agent": "zte-home-monitoring/1.0",
            }
        )
        self._auth_required = bool(config.router_password)
        self._authenticated = False
        self._login_lock = threading.Lock()

    @property
    def authenticated(self) -> bool:
        return self._authenticated

    def close(self) -> None:
        self._session.close()

    def _get_raw(self, fields: Sequence[str]) -> dict[str, str]:
        try:
            response = self._session.get(
                self.config.get_url,
                params={"isTest": "false", "multi_data": "1", "cmd": ",".join(fields)},
                timeout=self.config.http_timeout,
            )
        except requests.Timeout as exc:
            raise ZTEConnectionError(f"Router request timed out after {self.config.http_timeout}s") from exc
        except requests.RequestException as exc:
            raise ZTEConnectionError(f"Router request failed: {type(exc).__name__}") from exc

        if response.status_code != 200:
            raise ZTEConnectionError(f"Router returned HTTP {response.status_code}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise ZTEAPIError("Router returned invalid JSON") from exc

        if not isinstance(payload, dict):
            raise ZTEAPIError("Router JSON response is not an object")
        return {str(key): _normalize_value(value) for key, value in payload.items()}

    def _post_login(self, ld_token: str) -> dict[str, Any]:
        try:
            response = self._session.post(
                self.config.set_url,
                data=build_login_payload(self.config.router_password, ld_token),
                timeout=self.config.http_timeout,
            )
        except requests.Timeout as exc:
            raise ZTEConnectionError(f"Router login timed out after {self.config.http_timeout}s") from exc
        except requests.RequestException as exc:
            raise ZTEConnectionError(f"Router login failed: {type(exc).__name__}") from exc

        if response.status_code != 200:
            raise ZTEConnectionError(f"Router login returned HTTP {response.status_code}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise ZTEAPIError("Router login returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise ZTEAPIError("Router login response is not an object")
        return payload

    def login(self) -> None:
        """Authenticate once; retries transient failures with backoff, never bad credentials."""
        attempts = max(1, self.config.max_retries + 1)
        last_error: ZTEClientError | None = None
        for attempt in range(attempts):
            try:
                challenge = self._get_raw(["LD"]).get("LD", "")
                if not challenge:
                    raise ZTEAuthError("missing_challenge", "Router did not return an LD login challenge")
                result = parse_login_result(self._post_login(challenge))
                if not result.success:
                    raise ZTEAuthError(result.error or "login_rejected", f"Router login rejected: {result.error}")
                self._authenticated = True
                logger.info("Authenticated to ZTE router")
                return
            except ZTEAuthError:
                self._authenticated = False
                raise
            except ZTEClientError as exc:
                last_error = exc
                self._authenticated = False
                if attempt + 1 < attempts:
                    delay = min(
                        self.config.retry_backoff_base * (2**attempt),
                        self.config.retry_backoff_max,
                    )
                    logger.warning("Login attempt %d/%d failed (%s); retrying in %.1fs", attempt + 1, attempts, exc, delay)
                    self._sleep(max(0.0, delay))
        raise last_error or ZTEConnectionError("Router login failed")

    def _ensure_authenticated(self) -> None:
        if not self._auth_required or self._authenticated:
            return
        with self._login_lock:
            if not self._authenticated:
                self.login()

    def _chunks(self, fields: Sequence[str]) -> list[list[str]]:
        unique = list(dict.fromkeys(fields))
        size = self.config.request_chunk_size
        return [unique[i : i + size] for i in range(0, len(unique), size)]

    def get_fields(self, fields: Sequence[str]) -> dict[str, str]:
        """Read fields using grouped requests; re-authenticate once on session expiry."""
        if not fields:
            return {}
        self._ensure_authenticated()

        chunks = self._chunks(fields)
        if chunks:
            chunks[0] = list(dict.fromkeys([*chunks[0], *SESSION_SENTINELS]))

        def fetch_all() -> dict[str, str]:
            merged: dict[str, str] = {}
            for chunk in chunks:
                merged.update(self._get_raw(chunk))
            return merged

        data = fetch_all()
        if self._auth_required and self._authenticated and not is_session_indicator(data):
            logger.warning("Router session appears expired; re-authenticating")
            with self._login_lock:
                self._authenticated = False
            self._ensure_authenticated()
            data = fetch_all()
        return data

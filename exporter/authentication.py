"""Authentication helpers for the ZTE goform LOGIN flow.

Verified against `js/config/config.js`, `js/util.js`, `js/service.js` of
firmware BD_COSGRMC888A UltraV1.0.0B20:

  WEB_ATTR_IF_SUPPORT_SHA256 = 2
  paswordAlgorithmsCookie(s) = SHA256(s) -> uppercase hex
  password = SHA256_upper(SHA256_upper(plaintext) + LD)
  POST /goform/goform_set_cmd_process
       isTest=false&goformId=LOGIN&password=<hash>
  result: "0"/"4" = success, "3" = bad password, "5" = locked
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class LoginResult:
    success: bool
    code: str
    error: str | None = None


def sha256_upper(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest().upper()


def compute_password_hash(password: str, ld_token: str) -> str:
    return sha256_upper(f"{sha256_upper(password)}{ld_token}")


def build_login_payload(password: str, ld_token: str) -> dict[str, str]:
    return {
        "isTest": "false",
        "goformId": "LOGIN",
        "password": compute_password_hash(password, ld_token),
    }


def parse_login_result(payload: object) -> LoginResult:
    if not isinstance(payload, dict):
        return LoginResult(False, "", "invalid_login_response")
    code = str(payload.get("result", "")).strip()
    if code in ("0", "4"):
        return LoginResult(True, code)
    if code == "3":
        return LoginResult(False, code, "bad_credentials")
    if code == "5":
        return LoginResult(False, code, "account_locked")
    return LoginResult(False, code, "login_rejected")


def is_session_indicator(data: object) -> bool:
    """Heuristic for an authenticated session using session-gated, non-radio fields.

    `user_ip_addr` is populated only with a valid cookie; with multi_data=1,
    `loginfo` returns "ok" only for a valid session on this firmware family.
    `loginfo` alone on a single-field query is unreliable, so it is checked
    only together with multi_data responses.
    """
    if not isinstance(data, dict):
        return False
    user_ip = str(data.get("user_ip_addr", "") or "").strip()
    loginfo = str(data.get("loginfo", "") or "").strip()
    return bool(user_ip) or loginfo == "ok"

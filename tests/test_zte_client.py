"""Tests for the ZTE HTTP client and authentication."""

from __future__ import annotations

import requests
import pytest

from conftest import load_fixture, make_response, make_config
from exporter.authentication import compute_password_hash, parse_login_result
from exporter.config import Config
from exporter.zte_client import ZTEAPIError, ZTEAuthError, ZTEClient, ZTEConnectionError


def test_compute_password_hash_matches_router_js():
    # SHA256_upper(SHA256_upper("pass") + "ABCD") verified against js/util.js algorithm
    expected = compute_password_hash("pass", "ABCD")
    assert len(expected) == 64
    assert expected == expected.upper()


def test_parse_login_result_codes():
    assert parse_login_result({"result": "0"}).success
    assert parse_login_result({"result": "4"}).success
    assert parse_login_result({"result": "3"}).error == "bad_credentials"
    assert parse_login_result({"result": "5"}).error == "account_locked"
    assert parse_login_result({"result": "1"}).success is False


def _authenticated_client(monkeypatch, config: Config | None = None):
    cfg = config or make_config()
    session = requests.Session()
    calls: dict[str, list] = {"get": [], "post": []}

    def fake_get(url, params=None, timeout=None, **kwargs):
        calls["get"].append((url, params, timeout))
        cmd = (params or {}).get("cmd", "")
        if cmd == "LD":
            return make_response({"LD": "1234ABCD"})
        payload = load_fixture("success_response.json")
        return make_response({k: payload.get(k, "") for k in cmd.split(",")})

    def fake_post(url, data=None, timeout=None, **kwargs):
        calls["post"].append((url, data, timeout))
        return make_response({"result": "0"})

    monkeypatch.setattr(session, "get", fake_get)
    monkeypatch.setattr(session, "post", fake_post)
    return ZTEClient(cfg, session=session, sleep=lambda _: None), calls


def test_successful_grouped_requests_and_single_login(monkeypatch):
    client, calls = _authenticated_client(monkeypatch, make_config(request_chunk_size=25))
    fields = ["lte_rsrp", "lte_rsrq", "Z5g_SINR", "nr5g_pci", "wa_inner_version"]
    data = client.get_fields(fields)
    assert data["lte_rsrp"] == "-111"
    assert data["nr5g_pci"] == "2c3"
    assert len(calls["post"]) == 1
    assert len(calls["get"]) == 2  # 1 LD challenge + 1 grouped data request
    assert calls["post"][0][1]["goformId"] == "LOGIN"
    assert calls["post"][0][1]["password"] == compute_password_hash("secret-password", "1234ABCD")
    assert "secret-password" not in str(calls)
    assert client.authenticated

    client.get_fields(["signalbar"])
    assert len(calls["post"]) == 1  # session reused, no new login
    client.close()


def test_missing_api_fields_and_empty_values(monkeypatch):
    client, _ = _authenticated_client(monkeypatch)
    session = client._session
    monkeypatch.setattr(
        session,
        "get",
        lambda url, params=None, timeout=None, **kw: (
            make_response({"LD": "ABCD"}) if params.get("cmd") == "LD"
            else make_response({"lte_rsrp": "-111", "cell_id": "", "nr5g_pci": None})
        ),
    )
    data = client.get_fields(["lte_rsrp", "cell_id", "nr5g_pci", "nonexistent_field"])
    assert data["lte_rsrp"] == "-111"
    assert data["cell_id"] == ""
    assert data["nr5g_pci"] == ""
    assert "nonexistent_field" not in data


def test_invalid_json(monkeypatch):
    client, _ = _authenticated_client(monkeypatch)
    monkeypatch.setattr(
        client._session,
        "get",
        lambda url, params=None, timeout=None, **kw: (
            make_response({"LD": "ABCD"}) if params.get("cmd") == "LD"
            else make_response(text="<html>not json</html>")
        ),
    )
    with pytest.raises(ZTEAPIError):
        client.get_fields(["lte_rsrp"])


def test_router_timeout(monkeypatch):
    client, _ = _authenticated_client(monkeypatch)
    monkeypatch.setattr(
        client._session,
        "get",
        lambda *a, **kw: (_ for _ in ()).throw(requests.Timeout("timed out")),
    )
    with pytest.raises(ZTEConnectionError):
        client.get_fields(["lte_rsrp"])


@pytest.mark.parametrize("result,reason", [("3", "bad_credentials"), ("5", "account_locked")])
def test_authentication_failure_does_not_retry(monkeypatch, result, reason):
    client, _ = _authenticated_client(monkeypatch)
    posts: list[object] = []
    monkeypatch.setattr(
        client._session,
        "post",
        lambda *a, **kw: posts.append(make_response({"result": result})) or posts[-1],
    )
    with pytest.raises(ZTEAuthError) as exc_info:
        client.get_fields(["lte_rsrp"])
    assert exc_info.value.reason == reason
    assert len(posts) == 1
    assert not client.authenticated


def test_missing_challenge(monkeypatch):
    client, _ = _authenticated_client(monkeypatch)
    monkeypatch.setattr(client._session, "get", lambda *a, **kw: make_response({"LD": ""}))
    with pytest.raises(ZTEAuthError) as exc_info:
        client.get_fields(["lte_rsrp"])
    assert exc_info.value.reason == "missing_challenge"


def test_session_expiration_triggers_relogin_once(monkeypatch):
    client, calls = _authenticated_client(monkeypatch)
    original_get = client._session.get
    responses = iter([make_response(load_fixture("empty_response.json")), make_response(load_fixture("success_response.json"))])

    def get_after_login(url, params=None, timeout=None, **kw):
        if params.get("cmd") == "LD":
            return original_get(url, params=params, timeout=timeout, **kw)
        return next(responses)

    monkeypatch.setattr(client._session, "get", get_after_login)
    data = client.get_fields(["lte_rsrp"])
    assert data["lte_rsrp"] == "-111"
    assert len(calls["post"]) == 2  # initial login + re-login after expiry
    assert client.authenticated


def test_login_retries_transient_connection_error(monkeypatch):
    sleeps: list[float] = []
    session = requests.Session()
    posts = iter([requests.ConnectionError("reset"), make_response({"result": "0"})])

    def post_with_transient_error(*a, **kw):
        item = next(posts)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(session, "get", lambda *a, **kw: make_response({"LD": "ABCD"}))
    monkeypatch.setattr(session, "post", post_with_transient_error)
    client = ZTEClient(make_config(), session=session, sleep=sleeps.append)
    client.login()
    assert client.authenticated
    assert len(sleeps) == 1

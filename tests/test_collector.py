"""Tests for the collector lifecycle, recovery, and HTTP endpoints."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest
import requests

from conftest import load_fixture, make_response, make_config
from exporter.collector import MetricsCollector
from exporter.config import Config
from exporter.main import create_http_server
from exporter.metrics import ZTEMetrics
from exporter.zte_client import ZTEClient, ZTEClientError


def _client_with_sequence(monkeypatch, responses, login: bool = False):
    session = requests.Session()
    iterator = iter(responses)

    def fake_get(url, params=None, timeout=None, **kwargs):
        item = next(iterator)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(session, "get", fake_get)
    if login:
        monkeypatch.setattr(session, "post", lambda *a, **kw: make_response({"result": "0"}))
    client = ZTEClient(make_config() if login else make_config(router_password=""), session=session, sleep=lambda _: None)
    return client


def test_collector_success(monkeypatch):
    client = _client_with_sequence(monkeypatch, [make_response(load_fixture("success_response.json"))])
    metrics = ZTEMetrics()
    collector = MetricsCollector(client, metrics, poll_interval=0.01, fields=["lte_rsrp"])

    assert collector.collect_once() is True
    body = generate_latest_for(metrics)
    assert "zte_up 1.0" in body
    assert "zte_lte_rsrp_dbm -111.0" in body
    assert "zte_api_errors_total 0.0" in body


def generate_latest_for(metrics: ZTEMetrics) -> str:
    from prometheus_client import generate_latest
    from prometheus_client.registry import CollectorRegistry

    registry = CollectorRegistry()
    registry.register(metrics)
    return generate_latest(registry).decode("utf-8")


def test_collector_failure_and_recovery(monkeypatch):
    client = _client_with_sequence(
        monkeypatch,
        [
            requests.Timeout("timeout"),
            make_response(text="<html>broken</html>"),
            make_response(load_fixture("empty_response.json")),
            make_response(load_fixture("success_response.json")),
        ],
    )
    metrics = ZTEMetrics()
    collector = MetricsCollector(client, metrics, poll_interval=0.01, fields=["lte_rsrp"])

    assert collector.collect_once() is False
    assert collector.collect_once() is False
    assert collector.collect_once() is False
    body = generate_latest_for(metrics)
    assert "zte_up 0.0" in body
    assert "zte_api_errors_total 3.0" in body
    assert "zte_lte_rsrp_dbm" not in body  # never published a fake zero

    assert collector.collect_once() is True
    body = generate_latest_for(metrics)
    assert "zte_up 1.0" in body
    assert "zte_lte_rsrp_dbm -111.0" in body
    assert "zte_api_errors_total 3.0" in body


def test_collector_never_raises_on_unexpected_error():
    class BrokenClient:
        def get_fields(self, fields):
            raise RuntimeError("boom")

    metrics = ZTEMetrics()
    collector = MetricsCollector(BrokenClient(), metrics, poll_interval=0.01, fields=["lte_rsrp"])
    assert collector.collect_once() is False
    assert "zte_up 0.0" in generate_latest_for(metrics)


def test_background_poll_loop_stops():
    calls = {"count": 0}

    def get_fields(_fields):
        calls["count"] += 1
        return {"lte_rsrp": "-111"}

    metrics = ZTEMetrics()
    collector = MetricsCollector(SimpleNamespace(get_fields=get_fields), metrics, poll_interval=0.005, fields=["lte_rsrp"])
    stop = threading.Event()
    thread = threading.Thread(target=collector.run_poll_loop, args=(stop,), daemon=True)
    thread.start()
    threading.Event().wait(0.03)
    stop.set()
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert calls["count"] >= 2


def test_http_endpoints_metrics_and_health():
    from prometheus_client.registry import CollectorRegistry

    registry = CollectorRegistry()
    metrics = ZTEMetrics(registry)
    metrics.update(load_fixture("success_response.json"))
    server = create_http_server(Config(exporter_port=0), registry)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=2) as resp:
            assert resp.status == 200
            assert json.loads(resp.read()) == {"status": "ok"}
        with urllib.request.urlopen(f"{base}/metrics", timeout=2) as resp:
            assert resp.status == 200
            body = resp.read().decode()
            assert "zte_lte_rsrp_dbm -111.0" in body
            assert "ROUTER_PASSWORD" not in body
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(f"{base}/unknown", timeout=2)
        assert exc.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

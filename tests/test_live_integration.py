"""Optional live integration test against the physical ZTE MC888A Ultra router.

Run explicitly with credentials from the local environment (never committed):

    ZTE_LIVE_TEST=1 ROUTER_PASSWORD='...' .venv/bin/pytest tests/test_live_integration.py -q

Skipped by default so unit tests never depend on hardware or credentials.
"""

from __future__ import annotations

import os

import pytest
from prometheus_client import generate_latest
from prometheus_client.registry import CollectorRegistry

from exporter.collector import CONFIRMED_FIELDS, MetricsCollector
from exporter.config import Config, load_dotenv
from exporter.metrics import ZTEMetrics
from exporter.zte_client import ZTEClient

if load_dotenv is not None:
    load_dotenv()

pytestmark = pytest.mark.skipif(
    os.getenv("ZTE_LIVE_TEST") != "1" or not os.getenv("ROUTER_PASSWORD"),
    reason="Set ZTE_LIVE_TEST=1 and ROUTER_PASSWORD (in shell or .env) to run against the physical router",
)


def test_live_authenticated_collection():
    config = Config.from_env()
    client = ZTEClient(config)
    try:
        collector = MetricsCollector(client, ZTEMetrics(), poll_interval=config.poll_interval)
        assert collector.collect_once() is True, "Live router collection failed; see docs/troubleshooting.md"
    finally:
        client.close()


def test_live_confirmed_fields_and_metrics():
    config = Config.from_env()
    client = ZTEClient(config)
    try:
        data = client.get_fields(CONFIRMED_FIELDS)
    finally:
        client.close()

    assert any(str(value).strip() for value in data.values()), "Router returned only empty fields"
    assert data.get("network_type") == "ENDC"
    assert data.get("signalbar"), "signalbar missing"
    assert data.get("wa_inner_version"), "wa_inner_version missing"

    registry = CollectorRegistry()
    metrics = ZTEMetrics(registry)
    metrics.update(data)
    body = generate_latest(registry).decode("utf-8")
    assert "zte_signal_bar" in body
    assert "zte_connection_info" in body

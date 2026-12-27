"""Tests for metric conversion and Prometheus exposition."""

from __future__ import annotations

import pytest
from prometheus_client import generate_latest
from prometheus_client.registry import CollectorRegistry

from conftest import load_fixture
from exporter.metrics import ZTEMetrics, parse_numeric, throughput_bytes_per_sec_to_bps


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("-111", -111.0),
        (" -3.5 ", -3.5),
        ("", None),
        (None, None),
        ("N/A", None),
        ("-1,5", None),
        ("nan", None),
        ("inf", None),
        (True, None),
    ],
)
def test_parse_numeric(raw, expected):
    assert parse_numeric(raw) == expected


def test_throughput_conversion():
    assert throughput_bytes_per_sec_to_bps("125000") == 1_000_000.0
    assert throughput_bytes_per_sec_to_bps("-5") is None
    assert throughput_bytes_per_sec_to_bps("") is None


def metric_value(body: str, name: str) -> float | None:
    for line in body.splitlines():
        if line.startswith(name + " "):
            return float(line.split()[-1])
    return None


def test_prometheus_exposition_and_missing_fields():
    registry = CollectorRegistry()
    metrics = ZTEMetrics(registry, now=lambda: 1700000000.0)
    metrics.update(load_fixture("success_response.json"))
    body = generate_latest(registry).decode("utf-8")

    assert metric_value(body, "zte_lte_rsrp_dbm") == -111.0
    assert metric_value(body, "zte_5g_sinr_db") == -3.5
    assert metric_value(body, "zte_signal_bar") == 2.0
    assert 'nr_pci="2c3"' in body  # original hex PCI preserved
    assert 'firmware_version="BD_COSGRMC888A UltraV1.0.0B20"' in body
    assert 'lte_band="LTE BAND 3"' in body
    assert 'nr_band="n1"' in body
    assert metric_value(body, "zte_rx_bytes_total") == 1048576.0
    assert metric_value(body, "zte_rx_throughput_bps") == 1_000_000.0  # 125000 bytes/s * 8
    assert metric_value(body, "zte_up") == 1.0
    assert metric_value(body, "zte_last_successful_scrape_timestamp") == 1700000000.0
    # Empty fields must not be published as zero
    assert "zte_lte_pci" not in body
    assert "zte_cell_id" not in body


def test_partial_data_preserves_last_good_values_and_marks_unavailable():
    registry = CollectorRegistry()
    metrics = ZTEMetrics(registry)
    metrics.update(load_fixture("success_response.json"))
    metrics.update({"lte_rsrp": "", "Z5g_SINR": "invalid"})
    body = generate_latest(registry).decode("utf-8")
    assert "zte_lte_rsrp_dbm -111.0" in body
    assert "zte_5g_sinr_db -3.5" in body

    metrics.set_up(False)
    metrics.inc_api_error()
    body = generate_latest(registry).decode("utf-8")
    assert "zte_up 0.0" in body
    assert "zte_api_errors_total 1.0" in body
    assert "zte_lte_rsrp_dbm -111.0" in body  # last successful value preserved


def test_byte_counter_handles_router_reconnect():
    registry = CollectorRegistry()
    metrics = ZTEMetrics(registry)
    metrics.update({"realtime_rx_bytes": "1000"})
    metrics.update({"realtime_rx_bytes": "1500"})
    assert metric_value(generate_latest(registry).decode(), "zte_rx_bytes_total") == 1500.0
    # Reconnect: router resets its per-connection counter to 200
    metrics.update({"realtime_rx_bytes": "200"})
    assert metric_value(generate_latest(registry).decode(), "zte_rx_bytes_total") == 200.0

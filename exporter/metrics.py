"""Prometheus metric definitions and value conversion for the ZTE exporter."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Iterator, Mapping
from typing import Any

from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from prometheus_client.registry import Collector, CollectorRegistry

SIGNAL_GAUGES: dict[str, tuple[str, str]] = {
    "zte_lte_rsrp_dbm": ("lte_rsrp", "LTE Reference Signal Received Power in dBm"),
    "zte_lte_rsrq_db": ("lte_rsrq", "LTE Reference Signal Received Quality in dB"),
    "zte_lte_snr_db": ("lte_snr", "LTE SNR/SINR in dB"),
    "zte_5g_rsrp_dbm": ("Z5g_rsrp", "5G NR Reference Signal Received Power in dBm"),
    "zte_5g_rsrq_db": ("Z5g_rsrq", "5G NR Reference Signal Received Quality in dB"),
    "zte_5g_sinr_db": ("Z5g_SINR", "5G NR SINR in dB"),
    "zte_signal_bar": ("signalbar", "Router-reported signal strength indicator (0-5 scale)"),
}

INFO_LABELS: tuple[tuple[str, str], ...] = (
    ("network_type", "network_type"),
    ("lte_band", "wan_active_band"),
    ("nr_band", "nr5g_action_band"),
    ("nr_pci", "nr5g_pci"),
    ("firmware_version", "wa_inner_version"),
)

UNKNOWN = "unknown"


def parse_numeric(value: Any) -> float | None:
    """Parse a router string into a finite float, or None for empty/invalid values."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return number


def parse_non_negative(value: Any) -> float | None:
    number = parse_numeric(value)
    if number is None or number < 0:
        return None
    return number


def throughput_bytes_per_sec_to_bps(value: Any) -> float | None:
    """Router realtime_*_thrpt values are bytes/s; normalize to bits/s."""
    number = parse_non_negative(value)
    return None if number is None else number * 8.0


class ZTEMetrics(Collector):
    """Thread-safe collector that preserves the last good value on failures."""

    def __init__(
        self,
        registry: CollectorRegistry | None = None,
        now: Any = time.time,
    ) -> None:
        self._lock = threading.Lock()
        self._now = now
        self._signal_values: dict[str, float] = {}
        self._info: dict[str, str] = {label: UNKNOWN for label, _ in INFO_LABELS}
        self._has_info = False
        self._rx_bytes: float | None = None
        self._tx_bytes: float | None = None
        self._last_rx_raw: float | None = None
        self._last_tx_raw: float | None = None
        self._rx_bps: float | None = None
        self._tx_bps: float | None = None
        self._up = False
        self._scrape_duration = 0.0
        self._last_success = 0.0
        self._api_errors = 0.0
        if registry is not None:
            registry.register(self)

    def update(self, data: Mapping[str, str]) -> None:
        """Apply a successful collection; missing or invalid fields are ignored."""
        with self._lock:
            self._up = True
            self._last_success = float(self._now())
            self._has_info = True
            for label, key in INFO_LABELS:
                raw = str(data.get(key, "") or "").strip()
                self._info[label] = raw if raw else UNKNOWN

            for metric_name, (key, _) in SIGNAL_GAUGES.items():
                value = parse_numeric(data.get(key))
                if value is not None:
                    self._signal_values[metric_name] = value

            self._update_byte_counter("rx", data.get("realtime_rx_bytes"))
            self._update_byte_counter("tx", data.get("realtime_tx_bytes"))

            rx_bps = throughput_bytes_per_sec_to_bps(data.get("realtime_rx_thrpt"))
            if rx_bps is not None:
                self._rx_bps = rx_bps
            tx_bps = throughput_bytes_per_sec_to_bps(data.get("realtime_tx_thrpt"))
            if tx_bps is not None:
                self._tx_bps = tx_bps

    def _update_byte_counter(self, direction: str, raw_value: Any) -> None:
        value = parse_non_negative(raw_value)
        if value is None:
            return
        last_raw = getattr(self, f"_last_{direction}_raw")
        current = getattr(self, f"_{direction}_bytes")
        if last_raw is None or current is None or value < last_raw:
            # Router reconnected / rebooted: per-connection counter reset.
            # Setting the counter to the new raw value lets Prometheus rate() handle the reset.
            new_counter = value
        else:
            new_counter = current + (value - last_raw)
        setattr(self, f"_last_{direction}_raw", value)
        setattr(self, f"_{direction}_bytes", new_counter)

    def set_up(self, up: bool) -> None:
        with self._lock:
            self._up = up

    def set_scrape_duration(self, seconds: float) -> None:
        with self._lock:
            self._scrape_duration = max(0.0, seconds)

    def inc_api_error(self) -> None:
        with self._lock:
            self._api_errors += 1

    def collect(self) -> Iterator[GaugeMetricFamily | CounterMetricFamily]:
        with self._lock:
            for metric_name, (_, description) in SIGNAL_GAUGES.items():
                if metric_name in self._signal_values:
                    yield GaugeMetricFamily(metric_name, description, value=self._signal_values[metric_name])

            if self._has_info:
                info = GaugeMetricFamily(
                    "zte_connection_info",
                    "ZTE router connection information (value is always 1)",
                    labels=[label for label, _ in INFO_LABELS],
                )
                info.add_metric([self._info[label] for label, _ in INFO_LABELS], 1.0)
                yield info

            if self._rx_bytes is not None:
                yield CounterMetricFamily(
                    "zte_rx_bytes_total",
                    "Cumulative received bytes reported by the router (resets on reconnect)",
                    value=self._rx_bytes,
                )
            if self._tx_bytes is not None:
                yield CounterMetricFamily(
                    "zte_tx_bytes_total",
                    "Cumulative transmitted bytes reported by the router (resets on reconnect)",
                    value=self._tx_bytes,
                )
            if self._rx_bps is not None:
                yield GaugeMetricFamily(
                    "zte_rx_throughput_bps",
                    "Instantaneous receive throughput in bits per second",
                    value=self._rx_bps,
                )
            if self._tx_bps is not None:
                yield GaugeMetricFamily(
                    "zte_tx_throughput_bps",
                    "Instantaneous transmit throughput in bits per second",
                    value=self._tx_bps,
                )

            yield GaugeMetricFamily("zte_up", "1 if the last router collection succeeded, 0 otherwise", value=1.0 if self._up else 0.0)
            yield GaugeMetricFamily("zte_scrape_duration_seconds", "Duration of the last router collection in seconds", value=self._scrape_duration)
            yield GaugeMetricFamily("zte_last_successful_scrape_timestamp", "Unix timestamp of the last successful collection", value=self._last_success)
            yield CounterMetricFamily("zte_api_errors_total", "Total number of router collection errors", value=self._api_errors)

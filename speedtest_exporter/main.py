"""Periodic, sequential speedtest Prometheus exporter using librespeed-cli.

Runs `librespeed-cli --json --telemetry-level disabled --no-icmp` on a
configurable interval (default 900s) outside any Prometheus scrape path.
Disabled by default because it generates real traffic on the 5G link.
"""

from __future__ import annotations

import json
import logging
import math
import os
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import Collector, CollectorRegistry

logger = logging.getLogger("speedtest_exporter")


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


class SpeedtestMetrics(Collector):
    """Thread-safe collector that preserves last successful speedtest values."""

    def __init__(self, now: Any = time.time) -> None:
        self._lock = threading.Lock()
        self._now = now
        self._enabled = False
        self._values: dict[str, float] = {}
        self._server_name = "unknown"
        self._up = False
        self._duration = 0.0
        self._last_success = 0.0
        self._runs = 0.0
        self._errors = 0.0

    def record_success(self, report: dict[str, Any], duration: float) -> None:
        # librespeed-cli --json emits download/upload in Mbps (verified against
        # upstream main.go), so convert to bits/s for Prometheus.
        metrics = {
            "speedtest_download_bps": _mbps_to_bps(report.get("download")),
            "speedtest_upload_bps": _mbps_to_bps(report.get("upload")),
            "speedtest_ping_ms": _finite_nonneg(report.get("ping")),
            "speedtest_jitter_ms": _finite_nonneg(report.get("jitter")),
        }
        server = report.get("server")
        server_name = "unknown"
        if isinstance(server, dict):
            name = str(server.get("name", "") or "").strip()
            server_name = name or "unknown"
        with self._lock:
            self._up = True
            self._duration = max(0.0, duration)
            self._last_success = float(self._now())
            self._runs += 1
            self._server_name = server_name
            for key, value in metrics.items():
                if value is not None:
                    self._values[key] = value

    def record_error(self, duration: float) -> None:
        with self._lock:
            self._up = False
            self._duration = max(0.0, duration)
            self._errors += 1

    def collect(self):  # noqa: C901 - simple sequential metric emission
        with self._lock:
            for name, description in (
                ("speedtest_download_bps", "Last successful LibreSpeed download speed in bits per second"),
                ("speedtest_upload_bps", "Last successful LibreSpeed upload speed in bits per second"),
                ("speedtest_ping_ms", "Last successful LibreSpeed latency in milliseconds"),
                ("speedtest_jitter_ms", "Last successful LibreSpeed jitter in milliseconds"),
            ):
                if name in self._values:
                    yield GaugeMetricFamily(name, description, value=self._values[name])

            info = GaugeMetricFamily(
                "speedtest_info",
                "Last successful speedtest server information (value is always 1)",
                labels=["server"],
            )
            if self._last_success:
                info.add_metric([self._server_name], 1.0)
                yield info

            yield GaugeMetricFamily("speedtest_up", "1 if the last speedtest succeeded, 0 otherwise", value=1.0 if self._up else 0.0)
            yield GaugeMetricFamily("speedtest_duration_seconds", "Duration of the last speedtest in seconds", value=self._duration)
            yield GaugeMetricFamily("speedtest_last_success_timestamp_seconds", "Unix timestamp of the last successful speedtest", value=self._last_success)
            yield GaugeMetricFamily("speedtest_runs_total", "Total successful speedtests", value=self._runs)
            yield GaugeMetricFamily("speedtest_errors_total", "Total speedtest failures", value=self._errors)


def _finite_nonneg(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _mbps_to_bps(value: Any) -> float | None:
    mbps = _finite_nonneg(value)
    return None if mbps is None else mbps * 1_000_000.0


def build_command(
    binary: str,
    interval: float,
    server_ids: tuple[str, ...] = (),
    extra_args: tuple[str, ...] = (),
    duration: int = 10,
) -> list[str]:
    command = [
        binary,
        "--json",
        "--telemetry-level", "disabled",
        "--no-icmp",
        "--duration", str(duration),
        "--timeout", str(max(5, min(60, int(interval)))),
    ]
    for server_id in server_ids:
        command.extend(["--server", server_id])
    command.extend(extra_args)
    return command


def run_speedtest(command: list[str], timeout: float) -> dict[str, Any]:
    """Execute one speedtest with a hard timeout; caller enforces no concurrency."""
    result = subprocess.run(  # noqa: S603 - command built from trusted config only
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise RuntimeError(f"librespeed-cli exited {result.returncode}: {detail[-1] if detail else 'no output'}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("librespeed-cli returned invalid JSON") from exc
    # librespeed-cli --json prints an array of reports (one per tested server).
    if isinstance(payload, list):
        if not payload or not isinstance(payload[0], dict):
            raise RuntimeError("librespeed-cli JSON array contains no report object")
        return payload[0]
    if not isinstance(payload, dict):
        raise RuntimeError("librespeed-cli JSON is not an object or array")
    return payload


class SpeedtestRunner:
    """Single-threaded, non-overlapping speedtest scheduler."""

    def __init__(
        self,
        command: list[str],
        metrics: SpeedtestMetrics,
        interval: float,
        timeout: float,
        enabled: bool,
        sleep: Any = time.sleep,
    ) -> None:
        self.command = command
        self.metrics = metrics
        self.interval = interval
        self.timeout = timeout
        self.enabled = enabled
        self._sleep = sleep

    def run_once(self) -> bool:
        start = time.monotonic()
        try:
            report = run_speedtest(self.command, self.timeout)
        except (subprocess.TimeoutExpired, OSError, RuntimeError) as exc:
            logger.warning("Speedtest failed: %s", exc)
            self.metrics.record_error(time.monotonic() - start)
            return False
        self.metrics.record_success(report, time.monotonic() - start)
        logger.info(
            "Speedtest succeeded: down=%.2f Mbps up=%.2f Mbps ping=%.1f ms",
            report.get("download", 0),
            report.get("upload", 0),
            report.get("ping", 0),
        )
        return True

    def run_loop(self, stop_event: threading.Event) -> None:
        if not self.enabled:
            logger.info("Speedtest disabled (SPEEDTEST_ENABLED=false); serving metrics only")
            stop_event.wait()
            return
        while not stop_event.is_set():
            self.run_once()
            stop_event.wait(self.interval)


def create_handler(registry: CollectorRegistry) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/metrics":
                payload = generate_latest(registry)
                content_type = CONTENT_TYPE_LATEST
            elif path == "/health":
                payload = b'{"status":"ok"}\n'
                content_type = "application/json"
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            logger.debug("HTTP %s - %s", self.address_string(), format % args)

    return Handler


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    enabled = os.getenv("SPEEDTEST_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")
    interval = _float_env("SPEEDTEST_INTERVAL", 900.0)
    timeout = _float_env("SPEEDTEST_TIMEOUT", 120.0)
    port = _int_env("EXPORTER_PORT", 9803, 1)
    duration = _int_env("SPEEDTEST_DURATION", 10, 1)
    server_ids = tuple(s.strip() for s in os.getenv("SPEEDTEST_TARGETS", "").split(",") if s.strip())
    extra_args = tuple(s.strip() for s in os.getenv("SPEEDTEST_EXTRA_ARGS", "").split() if s.strip())
    command = build_command(
        os.getenv("LIBRESPEED_BIN", "/bin/librespeed-cli"),
        interval=interval,
        server_ids=server_ids,
        extra_args=extra_args,
        duration=duration,
    )

    registry = CollectorRegistry()
    metrics = SpeedtestMetrics()
    registry.register(metrics)
    runner = SpeedtestRunner(command, metrics, interval, timeout, enabled)
    server = ThreadingHTTPServer(("0.0.0.0", port), create_handler(registry))
    server.daemon_threads = True
    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s, shutting down", signum)
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    thread = threading.Thread(target=runner.run_loop, args=(stop_event,), daemon=True, name="speedtest-runner")
    thread.start()
    logger.info("Speedtest exporter listening on :%d (enabled=%s, interval=%.0fs)", port, enabled, interval)
    try:
        server.serve_forever()
    finally:
        stop_event.set()
        server.server_close()
        thread.join(timeout=1)


if __name__ == "__main__":
    main()

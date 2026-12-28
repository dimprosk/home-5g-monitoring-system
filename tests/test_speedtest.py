"""Tests for the optional LibreSpeed exporter (no real network traffic)."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest
from prometheus_client import generate_latest
from prometheus_client.registry import CollectorRegistry

from speedtest_exporter.main import SpeedtestMetrics, SpeedtestRunner, build_command, run_speedtest


def test_build_command_contains_safety_flags():
    cmd = build_command("/bin/librespeed-cli", interval=900, server_ids=("123", "456"), duration=10)
    assert cmd[:4] == ["/bin/librespeed-cli", "--json", "--telemetry-level", "disabled"]
    assert "--no-icmp" in cmd
    assert cmd[cmd.index("--server") + 1] == "123"
    assert cmd.count("--server") == 2
    assert cmd[cmd.index("--timeout") + 1] == "60"
    assert cmd[cmd.index("--duration") + 1] == "10"


def test_run_speedtest_parses_json_array(monkeypatch):
    report = {"download": 50.0, "upload": 10.0, "ping": 12.3, "jitter": 1.5, "server": {"name": "Athens"}}
    fake = SimpleNamespace(returncode=0, stdout=json.dumps([report]), stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: fake)
    assert run_speedtest(["/bin/librespeed-cli"], timeout=30) == report


@pytest.mark.parametrize("returncode,stdout", [(1, ""), (0, "not json"), (0, "[]"), (0, "[1,2]"), (0, '"string"')])
def test_run_speedtest_rejects_failures(monkeypatch, returncode, stdout):
    fake = SimpleNamespace(returncode=returncode, stdout=stdout, stderr="server unreachable")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: fake)
    with pytest.raises(RuntimeError):
        run_speedtest(["/bin/librespeed-cli"], timeout=30)


def test_runner_preserves_last_values_on_failure(monkeypatch):
    registry = CollectorRegistry()
    metrics = SpeedtestMetrics(now=lambda: 1700000000.0)
    registry.register(metrics)
    calls = {"n": 0}

    def fake_run(command, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"download": 50.0, "upload": 10.0, "ping": 12.3, "jitter": 1.5, "server": {"name": "Athens"}}
        raise RuntimeError("network down")

    monkeypatch.setattr("speedtest_exporter.main.run_speedtest", fake_run)
    runner = SpeedtestRunner(["/bin/librespeed-cli"], metrics, interval=900, timeout=120, enabled=True)

    assert runner.run_once() is True
    first = generate_latest(registry).decode()
    assert "speedtest_download_bps 5e+07" in first
    assert 'speedtest_info{server="Athens"} 1.0' in first
    assert "speedtest_up 1.0" in first

    assert runner.run_once() is False
    second = generate_latest(registry).decode()
    assert "speedtest_download_bps 5e+07" in second  # preserved last good value
    assert "speedtest_up 0.0" in second
    assert "speedtest_errors_total 1.0" in second
    assert "speedtest_runs_total 1.0" in second


def test_disabled_metrics_do_not_publish_fake_telemetry():
    registry = CollectorRegistry()
    metrics = SpeedtestMetrics()
    registry.register(metrics)
    body = generate_latest(registry).decode()
    assert "speedtest_download_bps" not in body
    assert "speedtest_upload_bps" not in body
    assert "speedtest_info" not in body
    assert "speedtest_up 0.0" in body
    assert "speedtest_runs_total 0.0" in body

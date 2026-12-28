# Metrics Reference

All metrics are exposed by `zte-exporter` on `GET http://<host>:9802/metrics` (content type `text/plain; version=1.0.0`). Only metrics with valid, non-empty data are emitted. Signal gauges keep their last successful value when a later collection fails; `zte_up` and `zte_api_errors_total` reflect the failure.

## Signal quality

| Metric | Type | Source API field | Unit | Notes |
|---|---|---|---|---|
| `zte_lte_rsrp_dbm` | gauge | `lte_rsrp` | dBm | LTE Reference Signal Received Power. Confirmed live value `-111`. |
| `zte_lte_rsrq_db` | gauge | `lte_rsrq` | dB | LTE RSRQ. Confirmed live value `-16`. |
| `zte_lte_snr_db` | gauge | `lte_snr` | dB | LTE SNR (UI labels it SINR). Confirmed live value `-1.0`. |
| `zte_5g_rsrp_dbm` | gauge | `Z5g_rsrp` | dBm | 5G NR RSRP. Confirmed live value `-115`. |
| `zte_5g_rsrq_db` | gauge | `Z5g_rsrq` | dB | 5G NR RSRQ. Confirmed live value `-15`. |
| `zte_5g_sinr_db` | gauge | `Z5g_SINR` | dB | 5G NR SINR. Confirmed live value `-3.5`. |
| `zte_signal_bar` | gauge | `signalbar` | 0–5 (router scale) | Confirmed live value `2`. |

Interpretation (typical 5G NSA): RSRP > −95 dBm good, −95…−110 dBm moderate, < −110 dBm weak; SINR > 5 dB good, 0…5 dB moderate, < 0 dB poor. These are general guidelines, not router-specific thresholds.

## Connection information

| Metric | Type | Labels | Notes |
|---|---|---|---|
| `zte_connection_info` | gauge (always `1`) | `network_type`, `lte_band`, `nr_band`, `nr_pci`, `firmware_version` | `nr_pci` preserves the original **hexadecimal** string (e.g. `2c3`). Missing values become `"unknown"` rather than being dropped, so the time series stays stable. |

Source fields: `network_type` (`ENDC`), `wan_active_band` (`LTE BAND 3`), `nr5g_action_band` (`n1`), `nr5g_pci` (`2c3`), `wa_inner_version` (`BD_COSGRMC888A UltraV1.0.0B20`).

## Traffic (verified field names, units inferred from firmware JS)

| Metric | Type | Source API field | Unit | Notes |
|---|---|---|---|---|
| `zte_rx_bytes_total` | counter | `realtime_rx_bytes` | bytes | Per-connection cumulative received bytes; resets on WAN reconnect. Reconnect resets are absorbed in the exporter by rebasing, so `rate()` does not spike. |
| `zte_tx_bytes_total` | counter | `realtime_tx_bytes` | bytes | Same for transmitted bytes. |
| `zte_rx_throughput_bps` | gauge | `realtime_rx_thrpt` | bits/s | Raw bytes/s × 8. |
| `zte_tx_throughput_bps` | gauge | `realtime_tx_thrpt` | bits/s | Raw bytes/s × 8. |

`monthly_rx_bytes` / `monthly_tx_bytes` are collected by the client for future use but are not yet exported as Prometheus metrics, because monthly reset boundaries on this firmware are unverified. Throughput unit inference comes from `js/util.js:getDisplayVolume`; verify against live values with `tests/test_live_integration.py`.

## Exporter health

| Metric | Type | Description |
|---|---|---|
| `zte_up` | gauge | `1` if the last collection succeeded, `0` otherwise. |
| `zte_scrape_duration_seconds` | gauge | Duration of the last router collection cycle in seconds. |
| `zte_last_successful_scrape_timestamp` | gauge | Unix timestamp of the last successful collection (`0` before first success). Use `time() - zte_last_successful_scrape_timestamp` for staleness alerts. |
| `zte_api_errors_total` | counter | Total failed collection cycles (timeouts, HTTP errors, malformed JSON, empty responses, auth failures). |

## Blackbox exporter (gateway vs Internet)

| Metric | Labels | Description |
|---|---|---|
| `probe_success` | `probe_scope` (`gateway`/`internet`), `instance` | `1` if ICMP probe succeeded. |
| `probe_icmp_duration_seconds{phase="rtt"}` | same | ICMP round-trip time in seconds; multiply by 1000 for ms. |
| `probe_duration_seconds` | same | Total probe duration in seconds. |

## Optional speedtest exporter (port 9803)

| Metric | Type | Description |
|---|---|---|
| `speedtest_download_bps`, `speedtest_upload_bps` | gauge | Last successful LibreSpeed download/upload in bits/s (`librespeed-cli --json` reports Mbps; the exporter multiplies by 1 000 000). Omitted before first success. |
| `speedtest_ping_ms`, `speedtest_jitter_ms` | gauge | Last successful latency/jitter in ms. |
| `speedtest_info` | gauge (`1`) | Labels: `server` (LibreSpeed server name). Omitted before first success. |
| `speedtest_up` | gauge | `1` if the last speedtest succeeded, `0` otherwise. |
| `speedtest_duration_seconds` | gauge | Duration of the last speedtest run. |
| `speedtest_last_success_timestamp_seconds` | gauge | Unix timestamp of last success (`0` initially). |
| `speedtest_runs_total`, `speedtest_errors_total` | counter | Successful / failed test counts. |

## Example PromQL

```promql
# 5-minute average download throughput from counter
rate(zte_rx_bytes_total[5m]) * 8

# Time since last successful router poll
time() - zte_last_successful_scrape_timestamp

# Gateway vs Internet ICMP latency (ms)
probe_icmp_duration_seconds{phase="rtt"} * 1000

# Signal quality check (weak 5G)
zte_5g_rsrp_dbm < -110
```

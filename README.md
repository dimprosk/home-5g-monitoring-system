# ZTE Home 5G Monitoring System

Local-first, free, self-hosted monitoring for **ZTE MC888A Ultra** (Cosmote Greece, firmware `BD_COSGRMC888A UltraV1.0.0B20`) using a read-only Prometheus exporter, Prometheus, Grafana, Blackbox ICMP probes, and an optional periodic speedtest.

## Features

- **Read-only router access:** only `GET /goform/goform_get_cmd_process` and `POST /goform/goform_set_cmd_process` with `goformId=LOGIN`. No band/cell lock, reboot, or configuration changes.
- **Persistent authenticated session** with grouped `multi_data=1` requests, automatic re-authentication, capped backoff on transient errors, and **no retries on bad credentials** (router locks after 5 failures).
- **Real signal metrics** (LTE & 5G NR RSRP/RSRQ/SINR, signal bar), connection info labels (network type, LTE/NR bands, hex NR PCI, firmware), and traffic counters/throughput.
- **Never fabricate values:** missing or gated fields are omitted; last good values are preserved on failures; `zte_up` and `zte_api_errors_total` report health.
- **Separate gateway vs Internet latency** via Blackbox ICMP to `192.168.1.1` vs `1.1.1.1` / `8.8.8.8`.
- **Auto-provisioned Grafana dashboard** with sections 0–E (signal, connection, traffic, latency, optional speedtest), color-coded good/moderate/weak/bad thresholds on every chart and an always-visible reference legend — e.g. RSRP `-112 dBm` shows orange (weak), matching the ranges in [docs/metrics-reference.md](docs/metrics-reference.md#dashboard-reference-thresholds).
- **No hardcoded credentials**, no secrets in logs or metrics.

## Quick start

```bash
cp .env.example .env
# Edit .env and set ROUTER_PASSWORD to your router admin password
docker compose up -d --build
```

- Grafana: http://localhost:3000 (default `admin` / `admin`, configurable in `.env`)
- Prometheus: http://localhost:9090
- Exporter: http://localhost:9802/metrics and http://localhost:9802/health

Use the default bridge stack (`docker compose up -d --build`) on **Docker Desktop (Windows/WSL2 or macOS)** — it reaches `192.168.1.1` directly here.

**Do not use `docker-compose.host-network.yml` on Docker Desktop.** It is intended only for native Linux hosts where the bridge cannot reach the router: on Docker Desktop, `network_mode: host` binds to the Docker VM's namespace while `host-gateway` resolves to a different address, so Prometheus cannot scrape `zte-exporter` and all `zte_*` Grafana panels stay empty. Native Linux usage:

```bash
docker compose -f docker-compose.yml -f docker-compose.host-network.yml up -d --build
```

### Optional speedtest

Disabled by default because it generates real traffic on the 5G link. In `.env`:

```env
SPEEDTEST_ENABLED=true
SPEEDTEST_INTERVAL=900
```

Then `docker compose up -d speedtest-exporter`. Runs are sequential (single thread), with configurable timeout (`SPEEDTEST_TIMEOUT`) and no telemetry upload (`--telemetry-level disabled`).

## Local development & tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
```

Run the exporter directly (without Docker):

```bash
ROUTER_PASSWORD='...' .venv/bin/python -m exporter.main
```

Optional live integration test against the physical router (skipped by default; reads `ROUTER_PASSWORD` from `.env` or shell):

```bash
ZTE_LIVE_TEST=1 .venv/bin/pytest tests/test_live_integration.py -q
```

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `ROUTER_HOST` | `192.168.1.1` | Router address (host or full URL) |
| `ROUTER_USERNAME` | empty | Reserved for multi-user firmwares; B20 `LOGIN` uses password only |
| `ROUTER_PASSWORD` | empty | Router admin password (**required for authenticated telemetry**) |
| `EXPORTER_PORT` | `9802` | Exporter HTTP port |
| `POLL_INTERVAL` | `5` | Background router poll interval (seconds) |
| `HTTP_TIMEOUT` | `5` | Router HTTP timeout (seconds) |
| `REQUEST_CHUNK_SIZE` | `25` | Max fields per grouped `goform` request |
| `MAX_RETRIES` | `3` | Retries for transient connection errors |
| `EXTRA_ROUTER_FIELDS` | empty | Comma-separated extra `goform` fields to request |
| `PROMETHEUS_PORT` | `9090` | Host port for Prometheus |
| `GRAFANA_PORT` | `3000` | Host port for Grafana |
| `PROMETHEUS_RETENTION` | `15d` | Prometheus time-series retention |
| `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` | `admin` / `admin` | Grafana initial admin credentials |
| `SPEEDTEST_ENABLED` | `false` | Enable periodic speedtests |
| `SPEEDTEST_INTERVAL` | `900` | Seconds between speedtests |
| `SPEEDTEST_TIMEOUT` | `120` | Hard timeout per run (seconds) |
| `SPEEDTEST_DURATION` | `10` | Download/upload test duration per direction (seconds) |
| `SPEEDTEST_TARGETS` | empty | Comma-separated LibreSpeed server IDs (empty = auto) |

## Repository layout

```
exporter/                    Python 3.11+ Prometheus exporter
  authentication.py          SHA256 challenge/response, result codes, session sentinels
  config.py                  environment configuration
  zte_client.py              persistent Session, grouped reads, re-authentication
  metrics.py                 thread-safe Prometheus collector, last-good-value logic
  collector.py               confirmed/discovered field lists, background poller
  main.py                    /metrics + /health HTTP server
speedtest_exporter/          optional LibreSpeed CLI wrapper + /metrics
prometheus/prometheus.yml    5s scrape, 15d retention (configurable), blackbox jobs
blackbox/blackbox.yml        ICMP modules + TCP fallbacks
grafana/provisioning/        auto-provisioned Prometheus datasource + dashboard provider
grafana/dashboards/          A–E dashboard (zte-5g-overview.json)
docs/                        architecture, repository research, API & metrics reference, troubleshooting
tests/                       unit tests with mocked HTTP + optional live integration test
```

## Verification status (honest report)

**Verified:**
- Router reachable at `192.168.1.1`; `wa_inner_version` = `BD_COSGRMC888A UltraV1.0.0B20`.
- Browser headers (`Referer`, `X-Requested-With`) are mandatory; with them, unauthenticated requests return `LD` (64 uppercase hex), `network_type="ENDC"`, `signalbar="2"`, while all cellular/traffic fields are empty.
- Confirmation of the exact login algorithm and field names from the router's own frontend JS (`js/config/config.js`, `js/service.js`, `js/util.js`, `js/login.js`).
- Unit tests: **36 passed, 2 skipped** (`.venv/bin/pytest -q`) covering authentication, grouped requests, error handling, metric conversion, collector recovery, HTTP endpoints, and speedtest logic.
- Live local exporter (no credentials): `/health` returned HTTP 200 `{"status":"ok"}`; `/metrics` exposed `zte_signal_bar`, `zte_connection_info`, `zte_up`, `zte_scrape_duration_seconds`, `zte_last_successful_scrape_timestamp`, `zte_api_errors_total` with no fabricated signal values.
- Docker image tags used in `docker-compose.yml` verified against Docker Hub tags.
- **Full Docker Compose stack verified running:** all 5 containers healthy/up; all 6 Prometheus scrape targets `up`; ICMP probes succeed with separated gateway vs Internet latency (e.g. `192.168.1.1` ≈ 3.3 ms, `1.1.1.1` ≈ 36 ms, `8.8.8.8` ≈ 43 ms); Grafana auto-provisioned datasource `Prometheus` and dashboard `ZTE MC888A Ultra — Home 5G Monitoring`; bridge network reaches the router without the host-network override.
- **Live authenticated collection verified on the physical router:** login succeeds and Prometheus ingests real values (`zte_5g_rsrp_dbm`, `zte_5g_sinr_db`, `zte_lte_rsrp_dbm`, `zte_connection_info` with `network_type="ENDC"`, `lte_band="LTE BAND 3"`, `nr_band="n1"`, `nr_pci="2c3"`, `firmware_version="BD_COSGRMC888A UltraV1.0.0B20"`, traffic counters and throughput). The router expires the admin session roughly every 5 minutes; the exporter re-authenticates automatically.
- **Optional speedtest verified live** (`SPEEDTEST_ENABLED=true`): `librespeed-cli` returns a JSON array with speeds in Mbps; the exporter parses the first report, converts Mbps → bits/s, and publishes e.g. `speedtest_download_bps 5.126e+07` (51.26 Mbps), `speedtest_upload_bps 3.96e+06` (3.96 Mbps), `speedtest_ping_ms 63.68`, `speedtest_info{server="Frankfurt, Germany (Clouvider)"}`.

**Not yet verified:**
- Live authenticated values for CA secondary-carrier payloads and monthly counters (not exported as metrics). No password was guessed, brute-forced, or sent to any external service.

## Documentation

- [Architecture](docs/architecture.md)
- [Repository Research & Authentication Findings](docs/repository-research.md)
- [Router API Reference](docs/router-api-reference.md)
- [Metrics Reference](docs/metrics-reference.md)
- [Troubleshooting](docs/troubleshooting.md)

## Legal / licensing note

The exporter is a clean-room Python implementation based on the router's own web UI JavaScript and documented protocol facts. No source code was copied from AGPL-3.0 projects (notably `papatsonis/zte-advanced-router-panel-ng`); MIT projects (`muraus/ioBroker.zte-mc888`, `ctih1/zte-wrapper`) were used only as protocol references. `librespeed-cli` is LGPL-3.0 and is invoked as an independent binary.

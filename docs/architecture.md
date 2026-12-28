# Architecture — ZTE Home 5G Monitoring System

## Design principles

- **Local-first & free:** everything runs on the user's own machine with open-source components, no cloud account, no paid API, no telemetry uploads (`--telemetry-level disabled`).
- **Read-only router access:** the only write-like HTTP request ever sent is `POST /goform/goform_set_cmd_process` with `goformId=LOGIN`. No router configuration is changed.
- **Decoupled polling:** router polls run in a background thread every `POLL_INTERVAL` seconds (default 5s); Prometheus scrapes `/metrics` from an in-memory snapshot. A scrape never blocks on a slow router.
- **Never fabricate values:** missing, unsupported, or gated router fields are omitted from `/metrics` rather than exported as `0`. On failures, the last good value of existing gauges is preserved and `zte_up` becomes `0`.
- **No secrets in logs or metrics:** `ROUTER_PASSWORD`, `LD`, and session cookies never appear in log messages, HTTP responses, or metric labels.

## Component overview

```
  ZTE MC888A Ultra (192.168.1.1)
          │  GET /goform/goform_get_cmd_process (grouped, multi_data=1)
          │  POST /goform/goform_set_cmd_process (goformId=LOGIN only)
          ▼
  ┌───────────────────────┐   /metrics (9802)   ┌──────────────┐
  │ zte-exporter (Python) │◀────────────────────│  Prometheus  │ (5s scrape, 15d)
  │  background poller    │                     └──────┬───────┘
  └───────────────────────┘                            │ PromQL
                                                       ▼
                                                 ┌──────────────┐
                                                 │   Grafana    │ (auto-provisioned)
                                                 └──────────────┘

  192.168.1.1, 1.1.1.1, 8.8.8.8 ──ICMP──▶ blackbox-exporter (9115) ──▶ Prometheus

  LibreSpeed servers ──HTTP(S)──▶ speedtest-exporter (9803, optional) ──▶ Prometheus
```

## Data flow

1. `exporter/zte_client.py` maintains one `requests.Session` with the router's required headers (`Referer`, `X-Requested-With`, `Accept`).
2. On first poll (or after session expiry), it fetches a fresh `LD` challenge (`GET cmd=LD`) and posts `SHA256_upper(SHA256_upper(password) + LD)` to `goformId=LOGIN`. Result `0` or `4` confirms login; `3` = bad password, `5` = locked. Authentication errors are **not** retried to avoid account lockout (`MAX_LOGIN_COUNT=5`); transient network errors are retried with capped exponential backoff.
3. Telemetry is requested in grouped `multi_data=1` requests (`REQUEST_CHUNK_SIZE`, default 25 fields) with `user_ip_addr` and `loginfo` appended to the first chunk as session sentinels.
4. If the sentinels indicate the session expired, the client re-authenticates once and re-reads the fields.
5. `exporter/metrics.py` converts raw router strings to Prometheus metrics with thread-safe state. Empty/invalid values are skipped; valid values replace cached values. Counters `zte_{rx,tx}_bytes_total` absorb per-connection resets so `rate()` stays meaningful.
6. `exporter/main.py` serves `/metrics` (Prometheus text exposition) and `/health` on port 9802 via `ThreadingHTTPServer` with graceful SIGTERM/SIGINT shutdown.

## Network placement

All services share a Docker bridge network `monitoring`. `ROUTER_HOST` defaults to `192.168.1.1` (LAN gateway). On Docker Desktop (Windows/WSL2 and macOS) this bridge reaches the LAN router directly, which is the recommended configuration.

The optional override `docker-compose.host-network.yml` is **native Linux only**, for hosts where the bridge cannot reach the router:

```bash
docker compose -f docker-compose.yml -f docker-compose.host-network.yml up -d --build
```

It puts `zte-exporter` on the host network and adds `zte-exporter:host-gateway` to Prometheus. On Docker Desktop this fails: `network_mode: host` binds to the Docker Desktop VM namespace while `host-gateway` resolves to a different interface, causing Prometheus `connection refused` and empty `zte_*` panels.

## Latency separation

`blackbox-exporter` runs two distinct probe jobs so local Wi-Fi/5G CPE latency is never confused with Internet latency:

- `blackbox-gateway` → `192.168.1.1` (`icmp_router`, `probe_scope="gateway"`)
- `blackbox-internet` → `1.1.1.1`, `8.8.8.8` (`icmp_internet`, `probe_scope="internet"`)

TCP fallback modules (`tcp_gateway`, `tcp_internet`) are defined in `blackbox/blackbox.yml` for environments where ICMP is blocked.

## Optional speedtests

`speedtest-exporter` wraps `librespeed-cli` (LGPL-3.0, invoked as a separate binary) with `--json --telemetry-level disabled --no-icmp`. It is disabled by default (`SPEEDTEST_ENABLED=false`) and, when enabled, runs one test every `SPEEDTEST_INTERVAL` seconds (default 900) in a single thread with a hard subprocess timeout (`SPEEDTEST_TIMEOUT`), so speedtests never overlap and never affect `/metrics` responsiveness. Last successful values are preserved across failures.

## Scope & limitations

- The exporter is read-only; it does not lock bands/cells, reboot, or change router settings.
- On ZTE firmwares, only one admin session per user is allowed: logging into the router web UI will kick out the exporter session, causing one re-authentication cycle.
- Authenticated field values, throughput units, and CA payload formats remain **unverified** until a live authenticated session on the physical router is tested (`tests/test_live_integration.py`).
- Docker daemon verification was unavailable in the development environment (see `README.md` verification notes).

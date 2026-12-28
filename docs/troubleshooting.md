# Troubleshooting

## 1. `zte_up == 0` or all cellular metrics missing

Check the exporter logs first:

```bash
docker compose logs --tail=100 zte-exporter
```

- **`missing_challenge` / `LD` empty:** the router only returns `LD` when the required browser headers are present (`Referer`, `X-Requested-With`). The client sets these automatically; verify you are not proxying/stripping headers.
- **`bad_credentials` (`result=3`):** `ROUTER_PASSWORD` in `.env` is wrong. Do not repeatedly attempt login — the router locks out after `MAX_LOGIN_COUNT=5` failures.
- **`account_locked` (`result=5`):** wait for the lockout timer to expire (the router UI shows the remaining time), then retry once with the correct password.
- **Router unreachable / timeout:** confirm `curl http://<ROUTER_HOST>/` works from the Docker host. On **native Linux only**, if the bridge cannot reach `192.168.1.1`, use the host-network override:
  ```bash
  docker compose -f docker-compose.yml -f docker-compose.host-network.yml up -d --build
  ```
  **Never use this override on Docker Desktop (Windows/WSL2 or macOS):** `network_mode: host` binds to the Docker VM namespace while `host-gateway` resolves elsewhere, so Prometheus cannot scrape `zte-exporter` (`connection refused`) and all `zte_*` panels stay empty. Instead, use the default bridge stack (`docker compose up -d --build`), which reaches the LAN router on this setup.

- **All `zte_*` Grafana panels empty but other panels show data:** check the Prometheus target `zte-exporter:9802` at http://localhost:9090/targets. If it is `down` with `connection refused`, you are running the host-network override on Docker Desktop — switch back to `docker compose up -d --build` as above.
- **All fields empty even after login:** the session may have been kicked by a web UI login; the client re-authenticates automatically on the next poll. If `user_ip_addr` and `loginfo` stay empty, see `docs/router-api-reference.md` and the optional live integration test.

## 2. Router web UI gets logged out / exporter keeps re-authenticating

ZTE firmwares allow only **one admin session** per user. Opening the router web UI kicks the exporter, and vice versa. This is expected. Use read-only monitoring for day-to-day operation; if a web UI session is needed briefly, expect one `Router session appears expired; re-authenticating` log line afterwards.

## 3. Prometheus reports `probe_success == 0` for gateway or Internet

- Check `docker compose logs zte-blackbox-exporter`.
- ICMP requires `NET_RAW` capability and `net.ipv4.ping_group_range` (both configured in `docker-compose.yml`); on some Windows/WSL2 environments raw ICMP from containers is blocked. Workaround: switch the module in `prometheus/prometheus.yml` from `icmp_router`/`icmp_internet` to `tcp_gateway`/`tcp_internet`, then reload Prometheus (`docker compose restart prometheus`).
- Distinguish gateway vs Internet: if `probe_scope="gateway"` fails, the problem is local (Wi-Fi/CPE to router); if only `probe_scope="internet"` fails, the issue is the 5G WAN or upstream.

## 4. Grafana dashboard is empty or shows "No data"

```bash
docker compose logs zte-grafana
curl -s http://localhost:9090/api/v1/targets | python3 -m json.tool | head -40
```

- Verify Prometheus datasource UID `prometheus` is provisioned (`grafana/provisioning/datasources/prometheus.yml`).
- Verify the dashboard file is mounted at `/var/lib/grafana/dashboards/zte-5g-overview.json` and the provider at `grafana/provisioning/dashboards/dashboards.yml`.
- Check that Prometheus targets `zte-exporter`, `blackbox-gateway`, `blackbox-internet`, `speedtest-exporter` are `up`.
- Remember: signal panels stay empty until valid values are collected (no fake zeros are emitted).

## 5. Speedtest panel stays empty

`speedtest-exporter` is disabled by default. To enable:

```env
SPEEDTEST_ENABLED=true
SPEEDTEST_INTERVAL=900
```

then `docker compose up -d --build speedtest-exporter`. Note this generates real download/upload traffic on the 5G connection; the first run starts immediately after container startup and takes ~45 seconds (`SPEEDTEST_DURATION` per direction plus server selection), then repeats every `SPEEDTEST_INTERVAL` seconds. Check `docker logs zte-speedtest-exporter` if `speedtest_up == 0`; `--no-icmp` is used by default to avoid container ICMP permission issues.

## 6. Running tests locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
```

Live router verification (requires real credentials in the environment, never committed):

```bash
ZTE_LIVE_TEST=1 ROUTER_PASSWORD='...' .venv/bin/pytest tests/test_live_integration.py -q
```

## 7. Security notes

- Never commit `.env`; `.gitignore` excludes it.
- Credentials and `LD` tokens are never written to logs, `/metrics`, or Prometheus labels.
- Grafana admin credentials come from `.env` (`GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`); change them before exposing Grafana beyond localhost.

# Repository Research — ZTE MC888A Ultra

Research performed on 2026-12-27 for the target device:

- **Model:** ZTE MC888A Ultra (Cosmote Greece)
- **Firmware:** `BD_COSGRMC888A UltraV1.0.0B20` (confirmed via `wa_inner_version`)
- **Router IP:** `192.168.1.1`
- **API:** `/goform/goform_get_cmd_process` (read), `/goform/goform_set_cmd_process` (login / write)

## Goal

Reuse proven, legally compatible API communication logic instead of inventing field names or an authentication scheme. **No source code was copied from any third-party repository**; the exporter is a clean-room implementation based on the documented protocol and on the router's own web UI JavaScript.

## Evaluated repositories

| Project | URL | License | Supported models / firmware | Auth | Metrics of interest | CA / traffic | Reuse decision |
|---|---|---|---|---|---|---|---|
| `papatsonis/zte-advanced-router-panel-ng` | https://github.com/papatsonis/zte-advanced-router-panel-ng | **AGPL-3.0** | Explicitly tested on **MC888A Ultra** (goform), plus MC801A, MC888, MC888B, MC889, MC889A/Pro; also ubus models | `goformId=LOGIN` (or `LOGIN_MULTI_USER`), `WEB_ATTR_IF_SUPPORT_SHA256 == "2"`, `SHA256(SHA256(pw) + LD)`, `POST /goform/goform_set_cmd_process`; result `0`/`4` ok, `3` bad password, `5` locked | Most complete goform field list (`GF_FAST`, `GF_SLOW`), LTE/5G signal, PCI, cell IDs, CA parsing, traffic | Yes — `lte_multi_ca_scell_info`, `lte_multi_ca_scell_sig_info`, `nr_multi_ca_scell_info`, `flux_*/realtime_*` | **Reference only.** AGPL-3.0 is copyleft including network use; copying its code would require AGPL-3.0 for our project. Field names and protocol facts are used as documentation, not copied code. |
| `muraus/ioBroker.zte-mc888` | https://github.com/muraus/ioBroker.zte-mc888 | **MIT** | ZTE MC888 5G FWA; uses a `network_`-prefixed field naming scheme differing from MC888A Ultra B20 | `LOGIN_MULTI_USER` + `AD` token `MD5(MD5(cr_version + wa_inner_version) + RD)`, `SHA256(SHA256(pw) + LD)`; single session per user | LTE/NR RSRP, RSRQ, SINR, RSSI, PCI (hex + dec), band, ARFCN, bandwidth, CA state, secondary carriers | Yes — `lte_multi_ca_scell_info`, `lte_multi_ca_scell_sig_info` | **Reference only.** MIT-compatible, but its `network_*` field names are for a different firmware family and do not match our confirmed B20 fields. Its session-conflict handling (one session per user, back-off when the web UI logs in) is valuable operational guidance. |
| `ctih1/zte-wrapper` | https://github.com/ctih1/zte-wrapper (PyPI `zte-wrapper` 1.0.8) | **MIT** | Tested on **MC888B** (new WebUI, more advanced auth); Python >=3.9 | More advanced/newer WebUI auth; authenticating logs off other admin sessions | Signal strength, band info, usage statistics | Partial | **Not used.** Different model/API generation, broad configuration/write feature set (port forwarding, SMS, firewall) contrary to our read-only requirement. |
| `nicjac/python-zte-mc801a` / `BluePerfectOne/cellsentry` / `git.zaage.it/robert/ZTE-MC801A-Prometeus-Exporter` (MC801A Prometheus exporters) | https://github.com/nicjac/python-zte-mc801a, https://github.com/BluePerfectOne/cellsentry (MIT), https://git.zaage.it/robert/ZTE-MC801A-Prometeus-Exporter (article CC BY-NC-SA 4.0) | MIT / CC BY-NC-SA 4.0 (article) | ZTE MC801A HyperBox 5G, `MC801A_Elisa3_B22` etc. | `goformId=LOGIN`, `SHA256(SHA256(pw) + LD)` when `WEB_ATTR_IF_SUPPORT_SHA256 == 2`, else Base64; single session | RSRP, RSRQ, SINR, throughput, temperatures | Limited | **Reference only.** Confirms the login hash algorithm and grouped `multi_data=1` queries; MC801A field names differ from our B20 firmware. |
| `rybirek/zte-modem-luci` (`docs/goform-api.md`) | https://github.com/rybirek/zte-modem-luci/blob/master/docs/goform-api.md | See repository | MC888, MC7010, MF297D, MF79U | Documents multiple hash variants, `LD` rotation after failed login, `result`/`psw_fail_num_str`/`login_lock_time`, `user_ip_addr` as session indicator | Session detection and error semantics | N/A | **Reference only.** Important operational findings adopted in our design (fresh `LD` per login attempt, session detection via non-radio fields, single-session warning). |

## Authentication findings (evidence from the target router itself)

The router's own web UI was inspected read-only over HTTP (`http://192.168.1.1/`):

- `js/config/config.js`: `HAS_LOGIN: true`, `MAX_LOGIN_COUNT: 5`, `LOGIN_SECURITY_SUPPORT: true`, **`WEB_ATTR_IF_SUPPORT_SHA256: 2`**, `DEVICE: "cpe/MC888"`.
- `js/util.js`: `paswordAlgorithmsCookie(e)` = `SHA256(e)`; `SHA256()` returns **uppercase hexadecimal**.
- `js/service.js` `login()`:
  - `LD` is retrieved via `getParams({nv:"LD"}).LD`, i.e. `GET /goform/goform_get_cmd_process?isTest=false&cmd=LD`.
  - `POST /goform/goform_set_cmd_process` with `isTest=false`, `goformId=LOGIN`, `password = SHA256_upper(SHA256_upper(plaintext_password) + LD)`.
  - `js/login.js` passes only `{password}` — **no username** for `LOGIN` (multi-user firmwares use `LOGIN_MULTI_USER` with `user` and `AD`; this firmware's `service.js` uses `LOGIN`).
  - Result codes in `service.js`: `"0"` and `"4"` = success, `"3"`/other = bad password, `"5"` = account locked.
  - `AD` is added by `ajaxRequest()` only for requests where `i=true` and `goformId != "LOGIN"`; read-only GETs do not require `AD`.
  - Requests use `Referer: http://<router>/` and `X-Requested-With: XMLHttpRequest`.
  - Session state is held in a cookie on the `requests.Session`; only **one administrator session** is allowed at a time (logging in again kicks out the web UI or another client).

### Observed unauthenticated behaviour on 2026-12-27

- A plain `curl` without browser headers returned HTTP 200 with **`wa_inner_version` = `BD_COSGRMC888A UltraV1.0.0B20`** and **all other fields empty**, including `LD=""`.
- Repeating the same request with `Referer: http://192.168.1.1/` and `X-Requested-With: XMLHttpRequest` returned:
  `LD="108C995B953C8A35561103E2014CF828EB654A99E310F87FAB94C2F4B7D2A04F"` (64 uppercase hex), `network_type="ENDC"`, `signalbar="2"`, `wa_inner_version="BD_COSGRMC888A UltraV1.0.0B20"`, while all cellular/traffic/session fields (`lte_rsrp`, `Z5g_SINR`, `nr5g_pci`, `user_ip_addr`, `loginfo`, `realtime_*`) remained `""`.

This confirms:
- **Browser headers are mandatory** for the router to return public fields and the `LD` challenge.
- Without a valid session, cellular and traffic fields are gated; `LD` is available once proper headers are sent.
- Live authentication with a real password remains **unverified** (no credentials were provided to this agent; none were guessed or brute-forced).
- The collector must never treat an empty response as "valid zero metrics"; it must trigger re-authentication and keep `zte_up` accurate.

### Session detection

Per `rybirek/zte-modem-luci` and `papatsonis/zte-advanced-router-panel-ng`:
- `loginfo` (`multi_data=1`) returns `"ok"` when logged in, empty otherwise (single `cmd=loginfo` is unreliable on some models).
- `user_ip_addr` is empty without a cookie and contains the client IP with a valid session, independent of SIM/cellular state.
- `LD` rotates after a failed login attempt; each authentication attempt must fetch a **fresh** `LD`. Respect `MAX_LOGIN_COUNT=5` and avoid rapid retries to prevent lockout.

## Read-only safety

All discovered `goformId` values other than `LOGIN`/`LOGIN_MULTI_USER` are configuration actions (band/cell lock, reconnect, reboot, reset counter). The exporter will **only** perform `GET /goform/goform_get_cmd_process` and `POST /goform/goform_set_cmd_process` with `goformId=LOGIN`. No router configuration is ever modified.

## Legal compatibility summary

- Our own code is written from scratch; no AGPL-3.0 source was copied.
- Protocol facts, endpoint paths, and field names are not copyrightable expression, and where implementation ideas were informed by MIT/AGPL projects they were independently implemented in Python.
- If any code were ever copied from `zte-advanced-router-panel-ng`, the entire combined work would have to be released under AGPL-3.0 — therefore it is explicitly avoided.

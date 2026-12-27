# ZTE MC888A Ultra — Router API Reference

Target: **ZTE MC888A Ultra**, Cosmote Greece, firmware `BD_COSGRMC888A UltraV1.0.0B20`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/goform/goform_get_cmd_process` | Read-only telemetry. Query params: `isTest=false`, `multi_data=1`, `cmd=<comma-separated fields>` |
| `POST` | `/goform/goform_set_cmd_process` | Only `goformId=LOGIN` is ever used by this project (authentication). URL-encoded body |

Required headers (verified live — without them the router returns empty values even for public fields and `LD`): `Referer: http://<router_host>/`, `X-Requested-With: XMLHttpRequest`, `Accept: application/json, text/javascript, */*; q=0.01`.

Response: JSON object, one key per requested `cmd`; **unsupported or gated fields are returned as empty strings `""`**, and missing keys are possible. Unknown fields must never break the collector.

Authentication (see `docs/repository-research.md`):

1. `GET` `cmd=LD` → string challenge (`LD`).
2. `POST` `goform_set_cmd_process` with `isTest=false&goformId=LOGIN&password=<SHA256_UPPER(SHA256_UPPER(password) + LD)>`.
3. `result` `0` or `4` = success; `3` = bad password; `5` = locked.
4. Reuse the session cookie across polls; `LD` must be re-fetched on every login attempt.

## Legend for "Status" column

- **Confirmed live**: returned a non-empty value during the initial live tests supplied with the project specification.
- **Requires login (verified field name)**: field name confirmed in this firmware's web UI JS; value observed as `""` in our unauthenticated probe, so the live authenticated value is not yet verified.
- **Candidate (unverified)**: field name exists in another ZTE goform firmware/project but has not been confirmed on B20; must be probed with an authenticated session before being relied upon.

## Confirmed live fields (initial source of truth)

| API field | Description | Type | Units | Actual returned value (observed) | Status |
|---|---|---|---|---|---|
| `network_type` | Network connection type | string | — | `ENDC` (5G NSA) | Confirmed live |
| `signalbar` | Router signal indicator | integer string | 0–5 (router scale) | `2` | Confirmed live |
| `lte_rsrp` | LTE Reference Signal Received Power | float string | dBm | `-111` | Confirmed live |
| `lte_rsrq` | LTE Reference Signal Received Quality | float string | dB | `-16` | Confirmed live |
| `lte_snr` | LTE SNR (UI labels it SINR) | float string | dB | `-1.0` | Confirmed live |
| `Z5g_rsrp` | 5G NR RSRP | float string | dBm | `-115` | Confirmed live |
| `Z5g_rsrq` | 5G NR RSRQ | float string | dB | `-15` | Confirmed live |
| `Z5g_SINR` | 5G NR SINR | float string | dB | `-3.5` | Confirmed live |
| `nr5g_pci` | 5G Physical Cell ID, **hexadecimal string** | hex string | — | `2c3` | Confirmed live |
| `nr5g_action_band` | Active 5G NR band | string | — | `n1` | Confirmed live |
| `wan_active_band` | Active LTE band | string | — | `LTE BAND 3` | Confirmed live |
| `wa_inner_version` | Firmware version | string | — | `BD_COSGRMC888A UltraV1.0.0B20` | Confirmed live |

Notes:
- The original hex representation of `nr5g_pci` must be preserved as an informational label (the router UI converts it with `parseInt(e.nr5g_pci, 16)` only for display).
- Field names are case-sensitive (`Z5g_rsrq`, `Z5g_SINR`, `nr5g_pci`).
- Our unauthenticated probe on 2026-12-27 returned `""` for all the above except `wa_inner_version`; this is due to session gating, not a field-name error.

## Cellular fields from this firmware's web UI (`js/service.js:getSignalStrength`)

All of the following are requested together by `getSignalStrength()` in `http://192.168.1.1/js/service.js` on this exact firmware, which establishes that the field names exist on B20. Values require an authenticated session and are therefore **not yet verified live**.

| API field | Description | Type | Units | Actual returned value | Status |
|---|---|---|---|---|---|
| `cell_id` | LTE Cell ID (hex) | hex string | — | `""` without session | Requires login (verified field name) |
| `lte_pci` | LTE Physical Cell ID (hex) | hex string | — | `""` without session | Requires login (verified field name) |
| `lte_rssi` | LTE RSSI | float string | dBm | `""` without session | Requires login (verified field name) |
| `rssi`, `rscp` | Legacy 2G/3G signal strength | float string | dBm | `""` without session | Requires login (verified field name) |
| `ecio` | 3G Ec/Io | float string | dB | `""` without session | Requires login (verified field name) |
| `wan_active_channel` | Active LTE EARFCN (downlink channel) | integer string | EARFCN | `""` without session | Requires login (verified field name) |
| `lte_ca_pcell_arfcn` | LTE CA primary cell EARFCN | integer string | EARFCN | `""` without session | Requires login (verified field name) |
| `lte_ca_pcell_band` | LTE CA primary cell band | string | — | `""` without session | Requires login (verified field name) |
| `lte_ca_pcell_bandwidth` | LTE CA primary cell bandwidth | integer string | MHz | `""` without session | Requires login (verified field name) |
| `lte_ca_pcell_freq` | LTE CA primary cell frequency/EARFCN | integer string | EARFCN | `""` without session | Requires login (verified field name) |
| `lte_ca_scell_band` | LTE CA secondary cell band | string | — | `""` without session | Requires login (verified field name) |
| `lte_ca_scell_bandwidth` | LTE CA secondary cell bandwidth | integer string | MHz | `""` without session | Requires login (verified field name) |
| `lte_ca_scell_arfcn` | LTE CA secondary cell ARFCN | integer string | EARFCN | `""` without session | Requires login (verified field name) |
| `lte_ca_scell_info` | Legacy LTE secondary cell info | semicolon-separated string | — | `""` without session | Requires login (verified field name) |
| `lte_multi_ca_scell_info` | LTE CA secondary cells layout (`index,pci,state,band,arfcn,bandwidth;...`) | semicolon-separated string | — | `""` without session | Requires login (verified field name) |
| `lte_multi_ca_scell_sig_info` | LTE CA secondary cells signal (`rsrp,rsrq,sinr,rssi,...;...`) | semicolon-separated string | dBm / dB | `""` without session | Requires login (verified field name) |
| `wan_lte_ca` | LTE carrier aggregation state (`ca_activated`, `ca_deactivated`) | string | — | `""` without session | Requires login (verified field name) |
| `ZCELLINFO_band` | LTE band name as reported in cell info | string | — | `""` without session | Requires login (verified field name) |
| `Z5g_dlEarfcn` | 5G downlink NR-ARFCN | integer string | NR-ARFCN | `""` without session | Requires login (verified field name) |
| `Z5g_snr` | Alternative 5G SINR field | float string | dB | `""` without session | Requires login (verified field name) |
| `Z5g_rssi` | 5G NR RSSI | float string | dBm | `""` without session | Requires login (verified field name) |
| `Z5g_CELL_ID` | Alternative 5G Cell ID | hex string | — | `""` without session | Requires login (verified field name) |
| `nr5g_cell_id` | 5G NR Cell ID (hex) | hex string | — | `""` without session | Requires login (verified field name) |
| `nr5g_action_channel` | Active 5G NR-ARFCN | integer string | NR-ARFCN | `""` without session | Requires login (verified field name) |
| `nr5g_action_nsa_band` | Active 5G NSA band | string | — | `""` without session | Requires login (verified field name) |
| `nr5g_bandwidth` | 5G NR bandwidth | integer string | MHz | `""` without session | Requires login (verified field name) |
| `nr5g_nsa_bandwidth` | 5G NR NSA bandwidth | integer string | MHz | `""` without session | Requires login (verified field name) |
| `nr5g_rsrp`, `nr5g_rsrq`, `nr5g_snr`, `nr5g_rssi` | Alternative 5G signal field names (used by some firmware variants / `zte-advanced-router-panel-ng`) | float string | dBm / dB | Not in B20 `getSignalStrength()` | Candidate (unverified) |
| `nr_multi_ca_scell_info` | 5G NR CA secondary cell entries | semicolon-separated string | — | `""` without session | Requires login (verified field name) |
| `network_cell_id`, `network_lte_rsrp`, `network_Z_PCI`, `network_Z5g_PCI`, `network_Z_dl_earfcn`, `network_ZCELLINFO_band` | `network_`-prefixed fields used by `ioBroker.zte-mc888` on another MC888 firmware variant | various | various | Not requested by B20 frontend | Candidate (unverified, likely different firmware) |

## Connection status fields (from `js/service.js` poll lists)

| API field | Description | Type | Units | Actual returned value | Status |
|---|---|---|---|---|---|
| `ppp_status` | WAN/PPP connection state, e.g. `ppp_connected` | string | — | `""` without session | Requires login (verified field name) |
| `modem_main_state` | Modem state, e.g. `modem_online` | string | — | `""` without session | Requires login (verified field name) |
| `network_provider` | Operator name | string | — | `""` without session | Requires login (verified field name) |
| `simcard_roam` | Roaming state | string | — | `""` without session | Requires login (verified field name) |
| `wan_ipaddr` | WAN IPv4 address | string | — | `""` without session | Requires login (verified field name) |
| `loginfo` | Session indicator (`"ok"` when logged in with `multi_data=1`) | string | — | `""` without session | Requires login (verified field name) |
| `user_ip_addr` | Client IP of the logged-in session | string | — | `""` without session | Requires login (verified field name) |
| `model_name` | Router model name | string | — | `""` without session | Requires login (verified field name) |
| `cr_version` | Firmware component version (used with `wa_inner_version` for `AD` on other models) | string | — | Not yet queried | Candidate (unverified) |
| `LD` | Login challenge token | 64 uppercase hex string | — | `108C995B953C8A35561103E2014CF828EB654A99E310F87FAB94C2F4B7D2A04F` (with required headers) | Confirmed live |

## Traffic fields (from `js/service.js` timer polling)

| API field | Description | Type | Units | Actual returned value | Status |
|---|---|---|---|---|---|
| `realtime_rx_bytes` | Cumulative received bytes for current connection | integer string | bytes | `""` without session | Requires login (verified field name, unit inferred) |
| `realtime_tx_bytes` | Cumulative transmitted bytes for current connection | integer string | bytes | `""` without session | Requires login (verified field name, unit inferred) |
| `realtime_rx_thrpt` | Instantaneous receive throughput | integer string | **bytes/s** (×8 → bps) | `""` without session | Requires login (verified field name, unit inferred) |
| `realtime_tx_thrpt` | Instantaneous transmit throughput | integer string | **bytes/s** (×8 → bps) | `""` without session | Requires login (verified field name, unit inferred) |
| `realtime_time` | Duration of current connection | integer string | seconds | `""` without session | Requires login (verified field name) |
| `monthly_rx_bytes` | Cumulative received bytes this month | integer string | bytes | `""` without session | Requires login (verified field name, unit inferred) |
| `monthly_tx_bytes` | Cumulative transmitted bytes this month | integer string | bytes | `""` without session | Requires login (verified field name, unit inferred) |
| `flux_realtime_rx_bytes`, `flux_realtime_tx_bytes`, `flux_realtime_rx_thrpt`, `flux_realtime_tx_thrpt`, `flux_monthly_rx_bytes`, `flux_monthly_tx_bytes` | Alternate `flux_`-prefixed traffic fields seen in `zte-advanced-router-panel-ng` for other goform firmwares | integer string | bytes / bytes/s | Not requested by B20 frontend | Candidate (unverified) |

**Unit derivation:** `js/util.js:getDisplayVolume(e, isRate)` multiplies the raw value by 8 when formatting a rate (`isRate=true`) and then scales by 1024 / 1048576 / 1073741824 with `b`, `Kb`, `Mb`, `Gb`, `Tb` labels; for byte counts (`isRate=false`) it scales by the same powers with `B`, `KB`, `MB`, `GB`, `TB` labels. Therefore raw counters are in **bytes** and raw throughput fields are in **bytes/s**. This inference is from the firmware's own formatting code and must be sanity-checked against live authenticated values.

**Counter semantics:** `realtime_*_bytes` is a per-connection counter (resets when the WAN connection drops), so it is **not** a monotonic Prometheus Counter across reconnects. `monthly_*_bytes` resets monthly. To avoid false `rate()` spikes, the exporter treats these carefully (see `docs/metrics-reference.md`) rather than blindly declaring them monotonic counters.

## Grouped request strategy

The firmware's own `getSignalStrength()` uses `getParams({nv:[...]})` → `multi_data=1` with ~43 fields in one request, and the timer polls ~65 fields in two grouped requests. `papatsonis/zte-advanced-router-panel-ng` chunks goform requests at 25 fields (`GF_CHUNK = 25`) as a conservative compatibility measure. Our collector will use grouped requests with a configurable chunk size (default 25) to stay well within backend limits while avoiding one HTTP request per metric.

## Verification status

- **Verified live:** the 12 fields in the first table (from the project specification), plus HTTP 200 behaviour, mandatory `Referer`/`X-Requested-With` headers, `LD` challenge retrieval with those headers, public `network_type="ENDC"` / `signalbar="2"` / `wa_inner_version`, and empty-field gating of all cellular/traffic fields without a session.
- **Verified from firmware frontend JS:** the field names in the subsequent tables (B20 `js/service.js`, `js/util.js`, `js/adm/network_info.js`, `js/home.js`).
- **Unverified:** login success with a real password, all authenticated field values, throughput units, CA payload formats, and candidate fields from other firmware variants. These require credentials and a real login session on the physical router; results will be recorded here when tested.

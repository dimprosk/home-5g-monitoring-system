"""Background polling and collection lifecycle."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence

from exporter.logging_config import get_logger
from exporter.metrics import ZTEMetrics
from exporter.zte_client import ZTEClient, ZTEClientError

logger = get_logger(__name__)

# Confirmed on the physical router (BD_COSGRMC888A UltraV1.0.0B20).
CONFIRMED_FIELDS: tuple[str, ...] = (
    "network_type",
    "signalbar",
    "lte_rsrp",
    "lte_rsrq",
    "lte_snr",
    "Z5g_rsrp",
    "Z5g_rsrq",
    "Z5g_SINR",
    "nr5g_pci",
    "nr5g_action_band",
    "wan_active_band",
    "wa_inner_version",
)

# Field names verified in this firmware's own web UI JS; values require a login session.
DISCOVERED_FIELDS: tuple[str, ...] = (
    "cell_id",
    "lte_pci",
    "lte_rssi",
    "wan_active_channel",
    "wan_lte_ca",
    "lte_ca_pcell_arfcn",
    "lte_ca_pcell_band",
    "lte_ca_pcell_bandwidth",
    "lte_ca_scell_band",
    "lte_ca_scell_bandwidth",
    "lte_multi_ca_scell_info",
    "lte_multi_ca_scell_sig_info",
    "ZCELLINFO_band",
    "Z5g_dlEarfcn",
    "Z5g_snr",
    "Z5g_rssi",
    "nr5g_cell_id",
    "nr5g_action_channel",
    "nr5g_bandwidth",
    "nr_multi_ca_scell_info",
    "ppp_status",
    "modem_main_state",
    "network_provider",
    "wan_ipaddr",
    "model_name",
    "realtime_rx_bytes",
    "realtime_tx_bytes",
    "realtime_rx_thrpt",
    "realtime_tx_thrpt",
    "realtime_time",
    "monthly_rx_bytes",
    "monthly_tx_bytes",
)

REQUEST_FIELDS: tuple[str, ...] = CONFIRMED_FIELDS + DISCOVERED_FIELDS


class MetricsCollector:
    """Polls the router independently of Prometheus scrapes."""

    def __init__(
        self,
        client: ZTEClient,
        metrics: ZTEMetrics,
        poll_interval: float = 5.0,
        fields: Sequence[str] = REQUEST_FIELDS,
    ) -> None:
        self.client = client
        self.metrics = metrics
        self.poll_interval = poll_interval
        self.fields = tuple(dict.fromkeys(fields)) if fields else REQUEST_FIELDS

    def collect_once(self) -> bool:
        """Run one collection cycle; never raises."""
        start = time.monotonic()
        try:
            data = self.client.get_fields(self.fields)
            if not any(str(value).strip() for value in data.values()):
                raise ZTEClientError("empty_router_response")
            self.metrics.update(data)
            logger.debug("Collection succeeded (%d non-empty fields)", sum(bool(str(v).strip()) for v in data.values()))
            return True
        except ZTEClientError as exc:
            logger.warning("Router collection failed: %s", exc)
            self.metrics.set_up(False)
            self.metrics.inc_api_error()
            return False
        except Exception as exc:  # pragma: no cover - defensive guard for continuous operation
            logger.error("Unexpected error during collection: %s", type(exc).__name__)
            self.metrics.set_up(False)
            self.metrics.inc_api_error()
            return False
        finally:
            self.metrics.set_scrape_duration(time.monotonic() - start)

    def run_poll_loop(self, stop_event: threading.Event) -> None:
        while not stop_event.is_set():
            try:
                self.collect_once()
            except Exception:  # pragma: no cover - no unhandled exception may terminate the loop
                logger.exception("Unhandled error in polling loop")
            stop_event.wait(self.poll_interval)

"""HTTP server and main entrypoint for the ZTE Prometheus exporter."""

from __future__ import annotations

import json
import logging
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from prometheus_client.registry import CollectorRegistry

from exporter.collector import REQUEST_FIELDS, MetricsCollector
from exporter.config import Config
from exporter.logging_config import configure_logging, get_logger
from exporter.metrics import ZTEMetrics
from exporter.zte_client import ZTEClient

logger = get_logger(__name__)


def create_handler(registry: CollectorRegistry) -> type[BaseHTTPRequestHandler]:
    class ExporterHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/metrics":
                payload = generate_latest(registry)
                self.send_response(200)
                self.send_header("Content-Type", CONTENT_TYPE_LATEST)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif path == "/health":
                payload = json.dumps({"status": "ok"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            logger.debug("HTTP %s - %s", self.address_string(), format % args)

    return ExporterHandler


def create_http_server(config: Config, registry: CollectorRegistry) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("0.0.0.0", config.exporter_port), create_handler(registry))
    server.daemon_threads = True
    return server


def main() -> None:
    config = Config.from_env()
    configure_logging(config.log_level)
    registry = CollectorRegistry()
    metrics = ZTEMetrics(registry)
    client = ZTEClient(config)
    collector = MetricsCollector(
        client,
        metrics,
        poll_interval=config.poll_interval,
        fields=(*REQUEST_FIELDS, *config.extra_fields),
    )
    server = create_http_server(config, registry)
    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s, shutting down", signum)
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    poller = threading.Thread(target=collector.run_poll_loop, args=(stop_event,), daemon=True, name="zte-poller")
    poller.start()
    logger.info("ZTE exporter listening on :%d (polling every %.1fs)", config.exporter_port, config.poll_interval)
    try:
        server.serve_forever()
    finally:
        stop_event.set()
        server.server_close()
        client.close()
        poller.join(timeout=config.http_timeout + 1)
        logging.shutdown()


if __name__ == "__main__":
    main()

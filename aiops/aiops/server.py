"""HTTP front end: Alertmanager webhook receiver plus Prometheus metrics. stdlib only."""
from __future__ import annotations

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .incidents import IncidentStore, parse_payload
from .summarizer import LLMProvider, get_provider, summarize

log = logging.getLogger("aiops")
MAX_BODY = 1_000_000


def render_metrics(store: IncidentStore, errors: int = 0) -> str:
    alerts, incidents = store.counters()
    return (
        "# HELP alerts_received_total Alerts received from Alertmanager webhooks.\n"
        "# TYPE alerts_received_total counter\n"
        f"alerts_received_total {alerts}\n"
        "# HELP incidents_total Incidents created after grouping related alerts.\n"
        "# TYPE incidents_total counter\n"
        f"incidents_total {incidents}\n"
        "# HELP aiops_webhook_errors_total Webhook requests rejected as malformed.\n"
        "# TYPE aiops_webhook_errors_total counter\n"
        f"aiops_webhook_errors_total {errors}\n"
    )


def make_handler(store: IncidentStore, provider: LLMProvider | None):
    state = {"errors": 0}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: str, ctype: str = "application/json") -> None:
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path == "/metrics":
                self._send(200, render_metrics(store, state["errors"]), "text/plain; version=0.0.4")
            elif self.path == "/healthz":
                self._send(200, '{"ok": true}')
            elif self.path == "/incidents":
                body = [summarize(i, provider).to_dict() for i in store.all()]
                self._send(200, json.dumps(body, indent=2))
            else:
                self._send(404, '{"error": "not found"}')

        def do_POST(self):  # noqa: N802
            if self.path != "/webhook":
                return self._send(404, '{"error": "not found"}')
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= MAX_BODY:
                    raise ValueError("bad length")
                alerts = parse_payload(json.loads(self.rfile.read(length)))
            except (ValueError, json.JSONDecodeError):
                state["errors"] += 1
                return self._send(400, '{"error": "invalid payload"}')
            touched = {}
            for alert in alerts:
                touched[store.add(alert).id] = None
            for incident in (i for i in store.all() if i.id in touched):
                log.info("incident %s", json.dumps(summarize(incident, provider).to_dict()))
            self._send(200, json.dumps({"incidents": list(touched)}))

        def log_message(self, fmt, *args):  # route access logs through logging
            log.debug(fmt, *args)

    return Handler


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    store = IncidentStore(window=float(os.environ.get("AIOPS_GROUP_WINDOW_SECONDS", "300")))
    # Not AIOPS_PORT: Kubernetes injects that as tcp://<ip>:<port> for a Service named "aiops".
    port = int(os.environ.get("AIOPS_LISTEN_PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(store, get_provider()))
    log.info("aiops listening on :%d", port)
    server.serve_forever()


if __name__ == "__main__":
    main()

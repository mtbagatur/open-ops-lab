"""Alert parsing, sanitisation and grouping into incidents.

Everything that arrives in a webhook is untrusted. Parsing reduces it to a
small, bounded, typed structure; free text is kept only as inert data.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

# Identifiers (alert names, namespaces, services) are restricted to a safe charset.
_IDENT_RE = re.compile(r"[^A-Za-z0-9_.:/-]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
MAX_IDENT = 63
MAX_TEXT = 300
# Only these annotation keys are ever read; everything else is dropped.
ANNOTATION_KEYS = ("summary", "description")


def clean_ident(value: object, default: str = "unknown") -> str:
    text = _IDENT_RE.sub("_", str(value or ""))[:MAX_IDENT]
    return text or default


def clean_text(value: object) -> str:
    """Bound length and strip control characters. Content is otherwise left as-is
    because it is only ever displayed, never interpreted."""
    return _CONTROL_RE.sub(" ", str(value or ""))[:MAX_TEXT]


@dataclass(frozen=True)
class Alert:
    fingerprint: str
    name: str
    status: str  # "firing" | "resolved"
    namespace: str
    service: str
    severity: str
    annotations: tuple[tuple[str, str], ...] = ()  # sanitised, display-only


def parse_payload(payload: object) -> list[Alert]:
    """Turn an Alertmanager webhook body into Alerts, skipping malformed entries."""
    if not isinstance(payload, dict):
        return []
    raw_alerts = payload.get("alerts")
    if not isinstance(raw_alerts, list):
        return []
    alerts: list[Alert] = []
    for raw in raw_alerts[:500]:
        if not isinstance(raw, dict):
            continue
        labels = raw.get("labels") if isinstance(raw.get("labels"), dict) else {}
        notes = raw.get("annotations") if isinstance(raw.get("annotations"), dict) else {}
        name = clean_ident(labels.get("alertname"))
        service = clean_ident(labels.get("service") or labels.get("job") or labels.get("app"))
        alerts.append(
            Alert(
                fingerprint=clean_ident(raw.get("fingerprint") or f"{name}/{service}"),
                name=name,
                status="resolved" if raw.get("status") == "resolved" else "firing",
                namespace=clean_ident(labels.get("namespace")),
                service=service,
                severity=clean_ident(labels.get("severity"), "none"),
                annotations=tuple((k, clean_text(notes[k])) for k in ANNOTATION_KEYS if k in notes),
            )
        )
    return alerts


@dataclass
class Incident:
    id: str
    namespace: str
    service: str
    first_seen: float
    last_seen: float
    alerts: dict[str, Alert] = field(default_factory=dict)  # latest state per fingerprint
    alerts_received: int = 0

    @property
    def status(self) -> str:
        return "firing" if any(a.status == "firing" for a in self.alerts.values()) else "resolved"


class IncidentStore:
    """In-memory store. An alert joins the incident for the same (namespace, service)
    if that incident was updated within `window` seconds; otherwise a new one opens."""

    def __init__(self, window: float = 300.0, clock=time.time):
        self.window = window
        self._clock = clock
        self._lock = threading.Lock()
        self._incidents: list[Incident] = []
        self._seq = 0
        self.alerts_received_total = 0
        self.incidents_total = 0

    def add(self, alert: Alert) -> Incident:
        now = self._clock()
        with self._lock:
            self.alerts_received_total += 1
            incident = next(
                (
                    i
                    for i in reversed(self._incidents)
                    if (i.namespace, i.service) == (alert.namespace, alert.service)
                    and now - i.last_seen <= self.window
                ),
                None,
            )
            if incident is None:
                self._seq += 1
                self.incidents_total += 1
                incident = Incident(f"inc-{self._seq:04d}", alert.namespace, alert.service, now, now)
                self._incidents.append(incident)
            incident.alerts[alert.fingerprint] = alert
            incident.alerts_received += 1
            incident.last_seen = now
            return incident

    def all(self) -> list[Incident]:
        with self._lock:
            return list(self._incidents)

    def counters(self) -> tuple[int, int]:
        with self._lock:
            return self.alerts_received_total, self.incidents_total

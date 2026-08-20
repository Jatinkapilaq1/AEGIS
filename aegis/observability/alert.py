"""PR-6 observability contract v1 (OBS-5): alert routing, dedup, rate-limit.

Alert conditions (closed set): `engine.failed`, `turn.error`,
`storage.lock.refused`, `health.dependency_down`. The evaluator observes the
structured log stream on the log worker thread (never a second execution path) and
deduplicates by `condition|session_id|engine` into rate-limit window buckets
(`AEGIS_ALERT_WINDOW_S`, default 60): occurrences inside a window increment `count`
and are **not** re-fired; the window's alert fires — with the accumulated `count` —
when the window elapses (on the first occurrence after the window, or via
`flush()`). Window `0` disables the window (every occurrence fires).

Alerting is **disabled unless configured**: `AEGIS_ALERT_ROUTES` unset means no
alerts fire. Fired alerts are emitted as `alert.fired` log records and written to the
configured sinks (`console` always available); sinks never echo payloads or secret
material (R-1/R-2).
"""
import logging
import sys
import time

from datetime import datetime, timezone

from aegis.observability.redact import redactor

CONDITIONS = frozenset({
    "engine.failed", "turn.error", "storage.lock.refused", "health.dependency_down",
})

_KNOWN_SINKS = frozenset({"console"})


def _iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc) \
        .isoformat(timespec="milliseconds").replace("+00:00", "Z")


class AlertRouter:
    def __init__(self):
        self._enabled = False
        self._window_s = 60.0
        self._sinks = ()
        self._state = {}            # dedup_key -> {"started", "count", "fields", ...}

    def configure(self, routes, window_s):
        routes = (routes or "").strip()
        self._enabled = bool(routes)
        try:
            window = float(window_s) if window_s is not None else 60.0
        except (TypeError, ValueError):
            window = 60.0
        self._window_s = window if window >= 0 else 60.0
        sinks = []
        for name in (n.strip() for n in routes.split(",") if n.strip()):
            if name in _KNOWN_SINKS:
                sinks.append(name)
            else:
                from aegis.observability import log as log_mod
                log_mod.emit("aegis.observability.alert", "config.invalid",
                             "invalid configuration value", logging.WARNING,
                             {"var": "AEGIS_ALERT_ROUTES", "value": name})
        self._sinks = tuple(sinks)
        self._state.clear()

    # ---- observers ----
    def feed(self, record):
        """Observe a structured log record (called on the log worker thread)."""
        event = getattr(record, "event", None)
        if not self._enabled or event not in CONDITIONS:
            return
        fields = getattr(record, "fields", None) or {}
        engine = fields.get("engine") if isinstance(fields, dict) else None
        self._observe(event, fields,
                      session_id=getattr(record, "session_id", "") or "",
                      request_id=getattr(record, "request_id", "") or "",
                      engine=engine)

    def notify(self, condition, fields=None, session_id="", request_id="", engine=None):
        """Direct observation (e.g. `health.dependency_down` from the health surface)."""
        if not self._enabled or condition not in CONDITIONS:
            return
        self._observe(condition, fields or {},
                      session_id=session_id or "", request_id=request_id or "",
                      engine=engine)

    # ---- window buckets + fire ----
    def _observe(self, condition, fields, session_id, request_id, engine):
        segments = [condition, session_id, str(engine or "")]
        key = "|".join(s for s in segments if s)
        if self._window_s == 0:
            self._fire(condition, key, 1, fields, session_id, request_id)
            return
        now = time.time()
        st = self._state.get(key)
        if st is None or now - st["started"] >= self._window_s:
            if st is not None:
                self._fire(st["condition"], key, st["count"], st["fields"],
                           st["session_id"], st["request_id"])
            self._state[key] = {"started": now, "count": 1, "condition": condition,
                                "fields": fields, "session_id": session_id,
                                "request_id": request_id}
        else:
            st["count"] += 1
            st["fields"] = fields
            st["session_id"] = session_id
            st["request_id"] = request_id

    def flush(self):
        """Materialize every window whose duration has elapsed (test/operator hook;
        production also fires on the first occurrence after a window)."""
        if not self._enabled or self._window_s == 0:
            return
        now = time.time()
        for key in list(self._state):
            st = self._state[key]
            if now - st["started"] >= self._window_s:
                self._fire(st["condition"], key, st["count"], st["fields"],
                           st["session_id"], st["request_id"])
                del self._state[key]

    def _fire(self, condition, key, count, fields, session_id, request_id):
        from aegis.observability import log as log_mod
        record = {
            "ts": _iso(time.time()),
            "alert": condition,
            "dedup_key": key,
            "count": count,
            "window_s": self._window_s,
            "session_id": session_id,
            "request_id": request_id,
            "fields": redactor.redact(fields or {}),
        }
        log_mod.emit("aegis.observability.alert", "alert.fired", "alert fired",
                     logging.WARNING, record)
        for sink in self._sinks:
            if sink == "console":
                print(f"[ALERT] {condition} dedup_key={key} count={count} "
                      f"window_s={self._window_s} session_id={session_id} "
                      f"request_id={request_id}",
                      file=sys.stderr)


router = AlertRouter()


def configure(routes, window_s=None):
    router.configure(routes, window_s)


def feed(record):
    router.feed(record)


def notify(condition, fields=None, session_id="", request_id="", engine=None):
    router.notify(condition, fields, session_id, request_id, engine)


def flush():
    router.flush()

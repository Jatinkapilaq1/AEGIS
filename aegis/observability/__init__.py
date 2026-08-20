"""PR-6 observability facade (docs/specs/observability_contract_v1.md).

`setup()` configures the `aegis` logger once per process; `get_logger(name)` returns a
bound logger whose `logger` field is the emitting module's `__name__`. Pure stdlib.
"""
from aegis.observability import redact, trace, log, alert
from aegis.observability.alert import flush
from aegis.observability.log import get_logger, setup, shutdown, emit, suspend, resume, sync
from aegis.observability.redact import redactor
from aegis.observability.middleware import RequestContextMiddleware

__all__ = [
    "redact", "trace", "log", "alert", "redactor",
    "get_logger", "setup", "shutdown", "emit", "suspend", "resume", "sync", "flush",
    "RequestContextMiddleware",
]

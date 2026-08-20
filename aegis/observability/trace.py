"""PR-6 observability contract v1 (OBS-2): request/session correlation context.

`request_id` / `session_id` live in stdlib `contextvars`. This is the mechanism the
contract requires: Starlette runs sync handlers in a threadpool via `anyio.to_thread`,
which copies the current context, so a request_id/session_id set by the pure-ASGI
middleware is visible inside the handler. A new `threading.Thread` (TurnWorker consumer,
session scan thread) does NOT inherit contextvars, so those seams set session_id
explicitly (OBS-2 rules) before emitting their records.
"""
import contextvars

request_id_var = contextvars.ContextVar("request_id", default="")
session_id_var = contextvars.ContextVar("session_id", default="")


def get_request_id():
    return request_id_var.get()


def get_session_id():
    return session_id_var.get()


def set_request_id(value):
    return request_id_var.set(value)


def reset_request_id(token):
    request_id_var.reset(token)


def set_session_id(value):
    return session_id_var.set(value)


def reset_session_id(token):
    session_id_var.reset(token)

import sys
import time

GREEN = "\033[92m"
CYAN = "\033[96m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

USE_COLOR = sys.stdout.isatty()

KIND_MAP = {"info": "info", "header": "header", "ok": "ok", "warn": "warn",
            "fail": "fail", "promo": "promo", "spin": "info"}

# Web driver hooks set by aegis.web.driver.attach().
_web_emit = None   # fn(kind, text)
_web_ask = None    # fn(prompt, default) -> str (blocking, from the browser)
_web_data = None   # fn(kind, payload) for structured data (findings, risk...)


def attach(emit, ask, data=None):
    global _web_emit, _web_ask, _web_data
    _web_emit, _web_ask, _web_data = emit, ask, data


def detach():
    global _web_emit, _web_ask, _web_data
    _web_emit = _web_ask = _web_data = None


def is_web_attached():
    """True when the web driver has hooked the UI layer."""
    return _web_emit is not None


def _emit(kind, text):
    global _web_emit
    if _web_emit:
        try:
            _web_emit(kind, text)
        except Exception:
            _web_emit = None


def emit_data(kind, payload):
    global _web_data
    if _web_data:
        try:
            _web_data(kind, payload)
        except Exception:
            _web_data = None


def c(text, color, bold=False):
    if not USE_COLOR:
        return text
    prefix = BOLD if bold else ""
    return f"{prefix}{color}{text}{RESET}"


def banner():
    text = r"""
   _____ _____ _____ _____ _____
  /  ___| ____/  ___|_   _|_   _|
  | |   |  _| \ `--.  | |   | |
  | |___| |___ `--. \ | |   | |
  \____|_____|\____/  |_|   |_|
  An AI Security Agent that explains like a doctor
    """
    print(c(text, CYAN, bold=True))
    # Web UI: the ASCII banner is CLI-only. The workspace frontend has its own
    # branded welcome screen (dashboard.js). Emitting the ASCII art into the
    # event stream caused it to render as a raw notice in the conversation.
    if not _web_emit:
        _emit("banner", text.strip())


def header(text):
    print()
    print(c(f"=== {text} ===", CYAN, bold=True))
    _emit("header", text)


def info(text):
    print(c(f"[i] {text}", DIM))
    _emit("info", text)


def ok(text):
    print(c(f"[+] {text}", GREEN))
    _emit("ok", text)


def warn(text):
    print(c(f"[!] {text}", YELLOW))
    _emit("warn", text)


def fail(text):
    print(c(f"[x] {text}", RED))
    _emit("fail", text)


def promo(text):
    print(c(f"[PROMO] {text}", MAGENTA))
    _emit("promo", text)


def ask(prompt, default=None, prompt_type=None):
    if _web_ask:
        return _web_ask(prompt, default, prompt_type)
    suffix = f" [{default}]" if default else ""
    answer = input(c(f"\n{prompt}{suffix} > ", YELLOW)).strip()
    if not answer and default:
        return default
    return answer


def confirm(prompt, default=True):
    if _web_ask:
        answer = _web_ask(prompt, "y" if default else "n")
        return answer.strip().lower() in ("y", "yes", "true", "1")
    hint = "Y/n" if default else "y/N"
    answer = input(c(f"\n{prompt} ({hint}) > ", YELLOW)).strip().lower()
    if not answer:
        return default
    return answer.startswith("y")


def pause():
    if _web_ask:
        _web_ask("Press Enter to continue", "")
        return
    input(c("\nPress Enter to continue...", DIM))


def spin(text):
    print(c(f"[~] {text}", CYAN))
    _emit("info", text)

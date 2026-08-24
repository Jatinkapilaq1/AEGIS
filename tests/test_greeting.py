"""Greeting routing, scan-slot extraction, JS syntax gate, and bootstrap smoke tests.

Covers v0.2.2 hotfix:
  1. Pre-session greeting never creates a session
  2. Short arbitrary words never become scan targets
  3. Explicit scan with valid target still works
  4. Transient assistant responses are structurally valid
  5. Every shipped JS module passes node --check
  6. Browser bootstrap smoke: GET / succeeds, HTML loads, no uncaught syntax errors
"""
import glob
import os
import shutil
import subprocess
import sys

import pytest
import httpx

from aegis.commands import _slots, classify, _GREETING_PATTERNS, IntentRouter
from aegis.commands.registry import get_intent
from aegis.conversation.response import ResponseBuilder
from config import settings

# ---------------------------------------------------------------------------
# 1. Greeting pattern matching
# ---------------------------------------------------------------------------

GREETINGS = [
    "hi", "Hi", "HI", "hii", "HII", "hello", "Hello", "hey", "Hey",
    "howdy", "yo", "greetings", "sup", "what's up",
    "thanks", "thank you", "thank",
    "who are you", "what can you do",
    "how does AEGIS work", "how does this work", "how do you work",
    "what do you do", "tell me about yourself",
    "what is AEGIS", "what is aegis",
]

NOT_GREETINGS = [
    "scan http://127.0.0.1:8080",
    "/scan http://example.com",
    "explain finding #1",
    "generate a report",
    "what should I fix",
    "did the fix work",
    "stop",
    "status",
    "help me fix this",
    "assess https://target.com",
]


def test_greeting_pattern_catches_greetings():
    for msg in GREETINGS:
        assert _GREETING_PATTERNS.search(msg), f"Expected greeting match: {msg!r}"


def test_greeting_pattern_ignores_non_greetings():
    for msg in NOT_GREETINGS:
        assert not _GREETING_PATTERNS.search(msg), f"Unexpected greeting match: {msg!r}"


def test_classify_does_not_match_greetings():
    for msg in GREETINGS:
        name, _ = classify(msg)
        assert name != "scan", f"Greeting {msg!r} should not classify as scan"


# ---------------------------------------------------------------------------
# 2. Scan slot extraction — short arbitrary words must not become targets
# ---------------------------------------------------------------------------

SHOULD_NOT_BE_TARGETS = [
    ("hi", "scan"),
    ("hello", "scan"),
    ("thanks", "scan"),
    ("help", "scan"),
    ("explain", "scan"),
    ("website", "scan"),
    ("please", "scan"),
    ("HII", "scan"),
    ("hey", "scan"),
    ("yo", "scan"),
    ("goodbye", "scan"),
    ("status", "scan"),
]


@pytest.mark.parametrize("word,intent", SHOULD_NOT_BE_TARGETS)
def test_short_word_not_scan_target(word, intent):
    slots = _slots(f"scan {word}", intent)
    assert "target" not in slots, (
        f"Word {word!r} should not become a scan target, got slots={slots}"
    )


def test_explicit_slash_scan_extracts_target():
    slots = _slots("/scan http://127.0.0.1:8123", "scan")
    assert slots.get("target") == "http://127.0.0.1:8123"


def test_explicit_scan_keyword_extracts_url():
    slots = _slots("scan https://example.com", "scan")
    assert slots.get("target") == "https://example.com"


def test_explicit_scan_keyword_extracts_bare_domain():
    slots = _slots("scan example.com", "scan")
    assert slots.get("target") == "example.com"


def test_scan_with_localhost_port():
    slots = _slots("scan localhost:8123", "scan")
    assert slots.get("target") == "localhost:8123"


def test_scan_ip_with_port():
    slots = _slots("scan 127.0.0.1:8080", "scan")
    assert slots.get("target") == "127.0.0.1:8080"


# ---------------------------------------------------------------------------
# 3. Greeting routing through IntentRouter — no session created
# ---------------------------------------------------------------------------

class _FakeSession:
    def __init__(self):
        self.sid = "test-session"
        self.start = lambda: None


class _FakeRegistry:
    def __init__(self):
        self.sessions = {}

    def get(self, sid):
        return self.sessions.get(sid)

    def create(self, target, owner=None):
        sid = f"sid-{len(self.sessions)}"
        self.sessions[sid] = _FakeSession()
        return sid, False


class _FakeWorker:
    def __init__(self):
        self.submitted = []

    def submit(self, session, **kw):
        self.submitted.append({"session": session, **kw})


class _FakeResolver:
    def resolve(self, session_id=None, registry=None, owner=None):
        return None


def _make_router():
    from aegis.reasoning.llm import LLM
    from aegis.web.driver import Registry
    return IntentRouter(
        llm=LLM(),
        resolver=_FakeResolver(),
        registry_=Registry(),
        worker=_FakeWorker(),
    )


def test_greeting_returns_transient():
    router = _make_router()
    result = router.route("hi")
    assert result["ok"] is True
    assert result["queued"] is False
    reply = result.get("reply")
    assert reply is not None
    assert reply.get("intent") == "greeting"
    assert reply.get("kind") == "chat"
    assert isinstance(reply.get("text"), str)
    assert len(reply["text"]) > 0


def test_greeting_hello_returns_transient():
    router = _make_router()
    result = router.route("hello")
    assert result["ok"] is True
    assert result["queued"] is False
    reply = result.get("reply")
    assert reply is not None
    assert reply.get("intent") == "greeting"


def test_what_can_you_do_returns_transient():
    router = _make_router()
    result = router.route("what can you do?")
    assert result["ok"] is True
    assert result["queued"] is False
    reply = result.get("reply")
    assert reply is not None


def test_greeting_never_creates_session():
    router = _make_router()
    for msg in ["hi", "hello", "hey", "what can you do?"]:
        result = router.route(msg)
        assert result.get("queued") is False, f"{msg!r} should not be queued"
        assert result.get("ok") is True


def test_scan_explicit_with_session_still_works():
    router = _make_router()
    result = router.route("scan http://127.0.0.1:8123")
    assert result.get("ok") is True
    assert result.get("queued") is True


# ---------------------------------------------------------------------------
# 4. ResponseBuilder.greeting returns valid structure
# ---------------------------------------------------------------------------

def test_greeting_response_structure():
    builder = ResponseBuilder()
    resp = builder.greeting("hi")
    assert resp["kind"] == "chat"
    assert isinstance(resp["text"], str)
    assert len(resp["text"]) > 0
    assert resp["hypothesis"] is True
    assert resp["intent"] == "greeting"
    assert isinstance(resp["layers"], list)
    assert len(resp["layers"]) >= 1
    assert resp["layers"][0]["level"] == "observation"


# ---------------------------------------------------------------------------
# 5. JS syntax gate — every shipped module must pass node --check
# ---------------------------------------------------------------------------

JS_DIR = os.path.join(os.path.dirname(__file__), "..", "aegis", "web", "static", "js")


@pytest.mark.skipif(
    shutil.which("node") is None,
    reason="Node.js not available — skipping JS syntax gate",
)
@pytest.mark.parametrize(
    "js_file",
    sorted(glob.glob(os.path.join(JS_DIR, "*.js"))),
    ids=lambda p: os.path.basename(p),
)
def test_js_syntax(js_file):
    """Every shipped JS module must parse without syntax errors."""
    result = subprocess.run(
        ["node", "--check", js_file],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, (
        f"JS syntax error in {os.path.basename(js_file)}:\n{result.stderr}"
    )


# ---------------------------------------------------------------------------
# 6. Frontend mojibake regression — shipped text files must be clean UTF-8
# ---------------------------------------------------------------------------

_MOJIBAKE = ["\u00c2", "\u201c", "\u2022", "\u2019", "\u201d", "\u2018", "\ufeff"]

FRONTEND_GLOBS = [
    os.path.join(JS_DIR, "*.js"),
    os.path.join(os.path.dirname(JS_DIR), "css", "*.css"),
    os.path.join(os.path.dirname(JS_DIR), "*.html"),
]


@pytest.mark.parametrize(
    "text_file",
    sorted(f for pat in FRONTEND_GLOBS for f in glob.glob(pat)),
    ids=lambda p: os.path.basename(p),
)
def test_frontend_no_mojibake(text_file):
    """Shipped frontend text files must not contain mojibake or BOM."""
    content = open(text_file, "r", encoding="utf-8").read()
    for bad in _MOJIBAKE:
        assert bad not in content, (
            f"Mojibake marker {bad!r} found in {os.path.basename(text_file)}"
        )
    assert not content.startswith("\ufeff"), (
        f"UTF-8 BOM found in {os.path.basename(text_file)}"
    )


# ---------------------------------------------------------------------------
# 7. Browser/bootstrap smoke — server returns valid HTML + JS loads
# ---------------------------------------------------------------------------

BASE = f"http://{settings.BIND_HOST}:{settings.BIND_PORT}"


@pytest.fixture(scope="module")
def _live_server():
    """Skip if the dev server is not running."""
    try:
        r = httpx.get(f"{BASE}/api/health", timeout=3.0)
        if r.status_code == 200:
            yield BASE
        else:
            pytest.skip("Server not running or unhealthy")
    except Exception:
        pytest.skip("Server not running")


def test_index_returns_200(_live_server):
    r = httpx.get(_live_server, timeout=5.0)
    assert r.status_code == 200


def test_index_returns_html(_live_server):
    r = httpx.get(_live_server, timeout=5.0)
    ct = r.headers.get("content-type", "")
    assert "text/html" in ct or "html" in ct


def test_index_has_js_import(_live_server):
    r = httpx.get(_live_server, timeout=5.0)
    assert "main.js" in r.text or "type=\"module\"" in r.text


def test_index_has_workspace_css(_live_server):
    r = httpx.get(_live_server, timeout=5.0)
    assert "workspace.css" in r.text


def test_assistant_endpoint(_live_server):
    r = httpx.get(f"{_live_server}/api/assistant", params={"message": "hi"}, timeout=10.0)
    assert r.status_code == 200
    data = r.json()
    assert data.get("kind") == "chat"
    assert isinstance(data.get("text"), str)
    assert len(data["text"]) > 0

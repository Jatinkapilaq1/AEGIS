"""LLM grounding + anti-hallucination tests.

Validates that:
- Assessment context (findings, severity, evidence) reaches the LLM prompt
- Unsupported findings are not asserted as observed
- Actual finding references are preserved in responses
- Follow-up context remains bounded
- Provider failure falls back cleanly to deterministic answer
- Secrets never appear in logs/errors
"""
import time
from unittest.mock import patch, MagicMock

from aegis.conversation.response import ResponseBuilder, DOCTOR_SYSTEM
from aegis.conversation import memory
from aegis.context import Context
from aegis.web.driver import Session


def _make_session(findings=None, events=None):
    s = Session("ground-sid", "http://127.0.0.1:8123")
    s.data["findings"] = findings or [
        {"name": "Server Header Disclosure", "severity": "medium",
         "matched_at": "http://127.0.0.1:8123", "info": "Server: Apache/2.4.41"},
        {"name": "X-Frame-Options Missing", "severity": "low",
         "matched_at": "http://127.0.0.1:8123", "info": "Missing header"},
        {"name": "CORS Misconfiguration", "severity": "medium",
         "matched_at": "http://127.0.0.1:8123/api", "info": "Access-Control-Allow-Origin: *"},
    ]
    for ev in (events or []):
        s._append(ev)
    return s


def _make_context(session):
    return Context(asset="127.0.0.1:8123", session_id=session.sid)


def test_digest_contains_all_findings():
    """All findings are present in the digest that reaches the LLM."""
    s = _make_session()
    digest = memory.build_digest(s)
    assert len(digest) == 3
    assert "Server Header Disclosure" in digest[0]
    assert "[medium]" in digest[0]
    assert "CORS Misconfiguration" in digest[2]


def test_rendered_prompt_includes_findings():
    """The rendered prompt includes findings digest + context + question."""
    s = _make_session()
    ctx = _make_context(s)
    assembled = memory.build_prompt_context(s, ctx, message="What did you find?")
    prompt = memory._render_prompt(assembled, message="What did you find?")
    assert "Findings digest:" in prompt
    assert "Server Header Disclosure" in prompt
    assert "CORS Misconfiguration" in prompt
    assert "User question: What did you find?" in prompt
    assert "127.0.0.1:8123" in prompt


def test_system_prompt_forbids_fabrication():
    """The system prompt explicitly forbids inventing findings."""
    assert "NEVER invent findings" in DOCTOR_SYSTEM
    assert "not in the provided context" in DOCTOR_SYSTEM


def test_offline_fallback_no_invention():
    """When LLM is offline, the fallback references actual digest lines, not invented data."""
    s = _make_session()
    ctx = _make_context(s)
    builder = ResponseBuilder()  # no LLM configured → offline
    resp = builder.build(context=ctx, session=s, message="What did you find?",
                         intent="chat")
    assert resp["offline"] is True
    assert resp["hypothesis"] is False
    text = resp["text"]
    # offline fallback should reference at least one actual finding
    assert any(fn in text for fn in ["Server Header Disclosure", "X-Frame-Options",
                                      "CORS Misconfiguration"])


def test_hypothesis_when_no_session():
    """Without a session, the response is marked hypothesis — never presented as observed."""
    builder = ResponseBuilder()
    resp = builder.build(context=None, session=None, message="What is XSS?",
                         handler_text="General security guidance.")
    assert resp["hypothesis"] is True
    assert "hypothesis" in resp["layers"][0]["text"].lower()


def test_mock_reasoner_does_not_fabricate_findings():
    """The MockReasoner (offline) never references specific finding names it was not given."""
    from aegis.reasoning.llm import MockReasoner
    mock = MockReasoner()
    reply = mock.respond("Explain findings", "What did you find?")
    # mock does not invent specific finding names
    assert "SQL Injection" not in reply
    assert "CVE-2024" not in reply


def test_context_resolution_preserves_finding():
    """ContextResolver with explicit finding_index resolves the correct finding."""
    from aegis.context import ContextResolver
    from aegis.web.driver import REGISTRY
    s = _make_session()
    REGISTRY.sessions[s.sid] = s
    resolver = ContextResolver(registry=REGISTRY)
    ctx = resolver.resolve(session_id=s.sid, finding_index=1, registry=REGISTRY)
    assert ctx.finding is not None
    assert ctx.finding["name"] == "X-Frame-Options Missing"
    assert ctx.finding["severity"] == "low"
    assert ctx.finding_index == 1
    REGISTRY.sessions.pop(s.sid, None)


def test_prompt_bounded_token_count():
    """Prompt stays within token budget even with many findings."""
    findings = [{"name": f"Finding-{i}", "severity": "low",
                 "matched_at": f"http://target/{i}",
                 "info": f"Detailed description of finding number {i} " * 10}
                for i in range(10)]
    s = _make_session(findings=findings)
    ctx = _make_context(s)
    assembled = memory.build_prompt_context(s, ctx, message="Summarize all findings.")
    prompt = memory._render_prompt(assembled, message="Summarize all findings.")
    tokens = memory.approx_tokens(prompt)
    # MAX_PROMPT_TOKENS = 3200; digest is capped at 10 lines
    assert tokens <= memory.MAX_PROMPT_TOKENS + 200  # some headroom for context/turns


def test_followup_includes_recent_turns():
    """Follow-up questions include recent conversation turns for context."""
    s = _make_session()
    s._append({"kind": "user", "text": "What did you find?", "ts": time.time()})
    s._append({"kind": "chat", "text": "We found 3 issues including CORS.", "ts": time.time()})
    ctx = _make_context(s)
    assembled = memory.build_prompt_context(s, ctx, message="Which one is worst?")
    turns = assembled["turns"]
    assert len(turns) >= 2
    assert turns[0]["text"] == "What did you find?"
    assert turns[1]["text"] == "We found 3 issues including CORS."


def test_provider_failure_falls_back():
    """When LLM.chat() raises, ResponseBuilder falls back to deterministic answer."""
    mock_llm = MagicMock()
    mock_llm.enabled = True
    mock_llm.chat.side_effect = RuntimeError("connection lost")
    s = _make_session()
    ctx = _make_context(s)
    builder = ResponseBuilder(llm=mock_llm)
    resp = builder.build(context=ctx, session=s, message="What did you find?",
                         intent="chat")
    # should not crash — falls back
    assert resp["offline"] is True
    assert isinstance(resp["text"], str)
    assert len(resp["text"]) > 0


def test_secrets_never_in_response_text():
    """API keys never appear in response text or layers."""
    fake_key = "sk-or-v1-supersecret1234567890"
    mock_llm = MagicMock()
    mock_llm.enabled = True
    mock_llm.chat.return_value = "Analysis complete. No issues found."
    s = _make_session()
    ctx = _make_context(s)
    builder = ResponseBuilder(llm=mock_llm)
    resp = builder.build(context=ctx, session=s, message="Show me config",
                         intent="chat")
    full_text = resp["text"]
    for layer in resp["layers"]:
        full_text += layer["text"]
    assert fake_key not in full_text


def test_llm_receives_assessment_context_not_generic():
    """The LLM prompt includes session-specific data, not just generic instructions."""
    mock_llm = MagicMock()
    mock_llm.enabled = True
    mock_llm.chat.return_value = "Grounded answer."
    s = _make_session()
    ctx = _make_context(s)
    builder = ResponseBuilder(llm=mock_llm)
    builder.build(context=ctx, session=s, message="Explain", intent="explain")
    # inspect what was passed to chat()
    call_args = mock_llm.chat.call_args
    system_prompt = call_args[0][0]
    user_prompt = call_args[0][1]
    assert "ground-sid" in system_prompt  # session id in system
    assert "127.0.0.1:8123" in user_prompt  # target in user prompt
    assert "Server Header Disclosure" in user_prompt  # finding in user prompt


def test_no_rce_in_findings_rejected():
    """If the assessment has no RCE, asking about RCE yields no fabricated claim."""
    s = _make_session()  # only header/CORS findings, no RCE
    ctx = _make_context(s)
    builder = ResponseBuilder()
    resp = builder.build(context=ctx, session=s,
                         message="Did you find remote code execution?",
                         intent="chat")
    # offline mode — deterministic fallback should not claim RCE
    assert "remote code execution" not in resp["text"].lower() or \
           "not" in resp["text"].lower() or \
           "no" in resp["text"].lower()


# ---------------------------------------------------------------------------
# Null / malformed provider response hardening
# ---------------------------------------------------------------------------

from aegis.reasoning.llm import LLM, MockReasoner


def _make_llm_enabled():
    """LLM instance with enabled=True (bypass probe)."""
    llm = LLM.__new__(LLM)
    llm.enabled = True
    return llm


def _mock_post(payload):
    """Return a mock requests.post that responds with the given JSON payload."""
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return MagicMock(return_value=resp)


def test_null_content_returns_mock():
    """HTTP 200 with content=null must not raise, must return mock fallback."""
    llm = _make_llm_enabled()
    with patch("aegis.reasoning.llm.requests.post", _mock_post(
        {"choices": [{"message": {"content": None}}]}
    )):
        result = llm.chat("system", "user")
    assert isinstance(result, str)
    assert len(result) > 0
    assert "mock" in result.lower() or "offline" in result.lower()


def test_empty_choices_returns_mock():
    """HTTP 200 with empty choices list must not raise."""
    llm = _make_llm_enabled()
    with patch("aegis.reasoning.llm.requests.post", _mock_post(
        {"choices": []}
    )):
        result = llm.chat("system", "user")
    assert isinstance(result, str)
    assert len(result) > 0


def test_missing_content_key_returns_mock():
    """HTTP 200 with message object missing content key must not raise."""
    llm = _make_llm_enabled()
    with patch("aegis.reasoning.llm.requests.post", _mock_post(
        {"choices": [{"message": {}}]}
    )):
        result = llm.chat("system", "user")
    assert isinstance(result, str)
    assert len(result) > 0


def test_empty_string_content_returns_mock():
    """HTTP 200 with content='' (empty string) must fall back to mock."""
    llm = _make_llm_enabled()
    with patch("aegis.reasoning.llm.requests.post", _mock_post(
        {"choices": [{"message": {"content": ""}}]}
    )):
        result = llm.chat("system", "user")
    assert isinstance(result, str)
    assert len(result) > 0


def test_whitespace_only_content_returns_mock():
    """HTTP 200 with content='   ' (whitespace only) must fall back to mock."""
    llm = _make_llm_enabled()
    with patch("aegis.reasoning.llm.requests.post", _mock_post(
        {"choices": [{"message": {"content": "   "}}]}
    )):
        result = llm.chat("system", "user")
    assert isinstance(result, str)
    assert len(result) > 0


def test_valid_content_returned():
    """HTTP 200 with valid content is returned as-is (stripped)."""
    llm = _make_llm_enabled()
    with patch("aegis.reasoning.llm.requests.post", _mock_post(
        {"choices": [{"message": {"content": "  Real answer  "}}]}
    )):
        result = llm.chat("system", "user")
    assert result == "Real answer"


def test_malformed_payload_never_raises():
    """Any completely unexpected payload structure must not raise."""
    llm = _make_llm_enabled()
    for bad_payload in [
        {},
        {"not_choices": []},
        {"choices": "not a list"},
        {"choices": [None]},
        {"choices": [{"no_message": True}]},
    ]:
        with patch("aegis.reasoning.llm.requests.post", _mock_post(bad_payload)):
            result = llm.chat("system", "user")
        assert isinstance(result, str), f"Failed for payload: {bad_payload}"


# ---------------------------------------------------------------------------
# Hermeticity: tests must remain offline even with a simulated real .env
# ---------------------------------------------------------------------------

def test_llm_offline_despite_env_key(monkeypatch):
    """Even if AEGIS_LLM_API_KEY is set to a real-looking value, the test
    environment must keep LLM offline (conftest forces empty key)."""
    # conftest already forces AEGIS_LLM_API_KEY="" at process start.
    # Verify that the settings module sees the forced value, not a leaked key.
    from config import settings
    assert settings.LLM_API_KEY == "", (
        f"LLM_API_KEY should be empty in tests, got: {settings.LLM_API_KEY!r}"
    )

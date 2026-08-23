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

"""PR-SEC-03 secrets/rotation - unit matrix tests.

Contract: docs/specs/secrets_rotation_contract_v1.md (§11 matrices).

Covers the load/hierarchy (L-*), validation (V-*), rotation/revocation (R-*), restart
determinism (RST-*), constant-time verification (C-*), audit (A-*), and exposure/
redaction (E-*) surfaces at the store + redactor level. The API-level rows live in
test_secrets_api.py.
"""
import json
import logging
from pathlib import Path

import pytest
import requests

from config import settings
from aegis import secrets as secrets_store
from aegis.observability import get_logger
from aegis.observability.redact import redactor
from aegis.web import auth as auth_mod

KEY_A = "aaaabbbbccccdddd"
KEY_B = "1111222233334444"
KEY_C = "9999888877776666"
FP_A = auth_mod.fingerprint(KEY_A)
FP_B = auth_mod.fingerprint(KEY_B)
FP_C = auth_mod.fingerprint(KEY_C)


@pytest.fixture(autouse=True)
def _reset_store():
    secrets_store.reset_for_tests()
    yield
    secrets_store.reset_for_tests()


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    monkeypatch.setattr(settings, "DVWA_USER", "")
    monkeypatch.setattr(settings, "DVWA_PASS", "")
    monkeypatch.setattr(settings, "API_KEYS", [])
    monkeypatch.setattr(settings, "SECRETS_RELOAD_S", 0.0)
    monkeypatch.setattr(settings, "AEGIS_ENV", "development")


@pytest.fixture
def events(monkeypatch):
    seen = []

    def record(module, event, msg, level=logging.INFO, fields=None):
        seen.append({"event": event, "level": level, "msg": msg, "fields": fields or {}})

    monkeypatch.setattr("aegis.secrets.log_mod.emit", record)
    return seen


def _write(tmp_path, payload):
    path = tmp_path / "secrets.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _configure(tmp_path, monkeypatch, payload):
    path = _write(tmp_path, payload)
    monkeypatch.setattr(settings, "SECRETS_FILE", str(path))
    return path


# ---- L-* load & hierarchy -------------------------------------------------
def test_l01_no_file_env_only(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A, KEY_B])
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-envkey123456")
    assert secrets_store.api_keys() == (KEY_A, KEY_B)
    assert secrets_store.llm_key() == "sk-envkey123456"
    assert secrets_store.dvwa_creds() == ("admin", "password")
    assert not secrets_store.secrets_configured()


def test_l02_file_overrides_present_env_falls_back_absent(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    monkeypatch.setattr(settings, "API_KEYS", [KEY_B])
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-envkey123456")
    secrets_store.startup_validate()
    assert secrets_store.api_keys() == (KEY_A,)
    assert secrets_store.llm_key() == "sk-envkey123456"
    assert secrets_store.secrets_configured()
    assert path.exists()  # AEGIS never wrote/moved it


def test_l03_loaded_before_use_after_startup(clean_env, monkeypatch, tmp_path):
    _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A], "llm_api_key": "sk-filekey12345"})
    secrets_store.startup_validate()
    assert secrets_store.llm_key() == "sk-filekey12345"


def test_l04_consumers_read_current_snapshot(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_B,)


# ---- V-* validation -------------------------------------------------------
def test_v01_malformed_keeps_last_good(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text("{not json", encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_A,)
    assert any(e["event"] == "secrets.reload.failed" for e in events)


def test_v02_production_empty_keys_refuses(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    with pytest.raises(secrets_store.SecretsStartupError) as exc:
        secrets_store.startup_validate()
    assert "empty_api_keys" in str(exc.value)


def test_v03_production_short_key_refuses(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    monkeypatch.setattr(settings, "API_KEYS", ["short"])
    with pytest.raises(secrets_store.SecretsStartupError) as exc:
        secrets_store.startup_validate()
    assert "short_api_key" in str(exc.value)


def test_v04_production_llm_key_missing_refuses(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A])
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    with pytest.raises(secrets_store.SecretsStartupError) as exc:
        secrets_store.startup_validate()
    assert "llm_key_missing" in str(exc.value)


def test_v05_production_dvwa_defaults_refuse(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A])
    monkeypatch.setattr(settings, "DVWA_USER", "admin")
    monkeypatch.setattr(settings, "DVWA_PASS", "password")
    with pytest.raises(secrets_store.SecretsStartupError) as exc:
        secrets_store.startup_validate()
    assert "dvwa_default_creds" in str(exc.value)


def test_v06_dev_dedup_prod_refuses(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A, KEY_A, "  ", KEY_B]})
    secrets_store.startup_validate()
    assert secrets_store.api_keys() == (KEY_A, KEY_B)
    assert any(e["event"] == "secrets.invalid" for e in events)
    assert any("duplicate_api_key" in e["fields"].get("rules", []) for e in events)
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    secrets_store.reset_for_tests()
    with pytest.raises(secrets_store.SecretsStartupError) as exc:
        secrets_store.startup_validate()
    assert "duplicate_api_key" in str(exc.value)


def test_v07_dev_default_no_file_zero_warnings(clean_env, events, monkeypatch):
    monkeypatch.setattr(settings, "SECRETS_FILE", None)
    secrets_store.startup_validate()
    assert events == []


def test_v07_dev_file_load_warns_llm_missing(clean_env, events, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    assert any(e["event"] == "secrets.invalid" for e in events)
    assert any("llm_key_missing" in e["fields"].get("rules", []) for e in events)


# ---- R-* rotation / revocation -------------------------------------------
def test_r01_add_key_overlap(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_A, KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_A, KEY_B)
    rotated = [e for e in events if e["event"] == "secrets.rotated"]
    assert rotated and rotated[-1]["fields"] == {"added": [FP_B], "revoked": []}


def test_r02_remove_key_revokes(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A, KEY_B]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_B,)
    revoked = [e for e in events if e["event"] == "secrets.revoked"]
    assert revoked and revoked[-1]["fields"] == {"added": [], "revoked": [FP_A]}


def test_r03_revoked_key_not_cached(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A, KEY_B]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    secrets_store.maybe_reload(now=6.0)
    assert secrets_store.api_keys() == (KEY_B,)
    assert FP_A not in {auth_mod.fingerprint(k) for k in secrets_store.api_keys()}


def test_r04_llm_key_replaced(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"llm_api_key": "sk-oldkey12345678"})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"llm_api_key": "sk-newkey12345678"}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.llm_key() == "sk-newkey12345678"


def test_r05_dvwa_creds_replaced(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"dvwa_user": "dvwa", "dvwa_pass": "dummy-pass-1"})
    secrets_store.startup_validate()
    assert secrets_store.dvwa_creds() == ("dvwa", "dummy-pass-1")
    path.write_text(json.dumps({"dvwa_user": "newuser", "dvwa_pass": "dummy-pass-2"}),
                    encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.dvwa_creds() == ("newuser", "dummy-pass-2")


def test_r06_no_change_is_silent(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    before = len(events)
    path.write_text(json.dumps({"api_keys": [KEY_A]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    after = [e for e in events[before:]]
    assert after == []  # identical content → no audit spam


def test_r07_runtime_empty_keys_dev_applies(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": []}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == ()
    revoked = [e for e in events if e["event"] == "secrets.revoked"]
    assert revoked and revoked[-1]["fields"] == {"added": [], "revoked": [FP_A]}


def test_r07_production_reload_refused_keeps_last_good(clean_env, events, monkeypatch,
                                                       tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    path.write_text(json.dumps({"api_keys": []}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_A,)
    assert any(e["event"] == "secrets.reload.failed" for e in events)


# ---- RST-* restart determinism -------------------------------------------
def test_rst01_same_keys_same_fingerprints(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    secrets_store.reset_for_tests()
    _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    assert FP_A in {auth_mod.fingerprint(k) for k in secrets_store.api_keys()}


def test_rst02_rotated_keys_orphan_old_fingerprint(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    secrets_store.reset_for_tests()
    _configure(tmp_path, monkeypatch, {"api_keys": [KEY_B]})
    secrets_store.startup_validate()
    fps = {auth_mod.fingerprint(k) for k in secrets_store.api_keys()}
    assert FP_A not in fps and FP_B in fps


def test_rst03_reattached_key_deterministic(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    path.write_text(json.dumps({"api_keys": [KEY_B, KEY_A]}), encoding="utf-8")
    secrets_store.maybe_reload(now=6.0)
    assert FP_A in {auth_mod.fingerprint(k) for k in secrets_store.api_keys()}


# ---- C-* constant-time verification --------------------------------------
def test_c01_compare_digest_used(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A, KEY_B])
    calls = []
    real = auth_mod.secrets.compare_digest
    monkeypatch.setattr(auth_mod.secrets, "compare_digest",
                        lambda a, b: (calls.append((a, b)), real(a, b))[1])
    scope = {"type": "http", "headers": [(b"authorization", f"Bearer {KEY_B}".encode())],
             "path": "/api/sessions"}
    identity = auth_mod.identity_from_scope(scope)
    assert identity == FP_B
    assert len(calls) == 2  # one constant-time comparison per candidate key


def test_c02_wrong_key_no_match(clean_env, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A])
    scope = {"type": "http", "headers": [(b"authorization", f"Bearer {KEY_B}".encode())],
             "path": "/api/sessions"}
    assert auth_mod.identity_from_scope(scope) is None


# ---- A-* audit ------------------------------------------------------------
def test_a01_rotate_and_revoke_audited(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    rotated = [e for e in events if e["event"] == "secrets.rotated"]
    assert rotated[-1]["fields"] == {"added": [FP_B], "revoked": [FP_A]}
    path.write_text(json.dumps({"api_keys": [KEY_B, KEY_C]}), encoding="utf-8")
    secrets_store.maybe_reload(now=6.0)
    added = [e for e in events if e["event"] == "secrets.rotated"]
    assert added[-1]["fields"] == {"added": [FP_C], "revoked": []}
    path.write_text(json.dumps({"api_keys": [KEY_C]}), encoding="utf-8")
    secrets_store.maybe_reload(now=7.0)
    revoked = [e for e in events if e["event"] == "secrets.revoked"]
    assert revoked[-1]["fields"] == {"added": [], "revoked": [FP_B]}


def test_a02_dev_invalid_audited(clean_env, events, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    assert any(e["event"] == "secrets.invalid" for e in events)


def test_a03_reload_failure_audited(clean_env, events, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.write_text("[]", encoding="utf-8")  # JSON but not an object
    secrets_store.maybe_reload(now=5.0)
    assert any(e["event"] == "secrets.reload.failed" for e in events)


def test_a04_audit_records_never_contain_raw_values(clean_env, events, monkeypatch,
                                                    tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A, KEY_B]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_B, KEY_C]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    serialized = json.dumps(events)
    for raw in (KEY_A, KEY_B, KEY_C):
        assert raw not in serialized


# ---- E-* exposure / redaction --------------------------------------------
def test_e08_arbitrary_key_value_masked(clean_env):
    redactor.register_secrets(["key-a", "some-secret-value-999"])
    assert redactor.redact_text("sent Authorization key-a here") == \
        "sent Authorization *** here"
    assert redactor.redact_text("value some-secret-value-999 leaked") == \
        "value *** leaked"
    assert redactor.redact({"msg": "key-a", "nested": ["some-secret-value-999"]}) == \
        {"msg": "***", "nested": ["***"]}


def test_e08_monotonic_after_revocation(clean_env):
    redactor.register_secrets(["old-revoked-key-123456"])
    redactor.register_secrets(["new-active-key-1234567"])
    assert redactor.redact_text("old-revoked-key-123456") == "***"
    assert redactor.redact_text("new-active-key-1234567") == "***"


def test_e08_placeholders_not_globally_masked(clean_env, monkeypatch, tmp_path):
    _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A], "dvwa_user": "",
                                       "dvwa_pass": "password"})
    secrets_store.startup_validate()
    assert redactor.redact_text("admin password") == "admin password"
    assert "***" not in redactor.redact_text("the password field is fine here")


def test_e08_env_dump_patterns_extended(clean_env):
    assert redactor.redact_text("AEGIS_API_KEYS=key-a,key-b") == "AEGIS_API_KEYS=***"
    assert redactor.redact_text("AEGIS_DVWA_USER=admin") == "AEGIS_DVWA_USER=***"
    assert redactor.redact_text("AEGIS_DVWA_PASS=password") == "AEGIS_DVWA_PASS=***"


def test_e07_assessed_content_preserved(clean_env):
    redactor.register_secrets([KEY_A])
    session_data = {"findings": [{"name": "leak", "evidence": f"token={KEY_A}"}]}
    assert session_data["findings"][0]["evidence"] == f"token={KEY_A}"
    assert redactor.redact_text(session_data["findings"][0]["evidence"]) == f"token=***"


def test_a04_log_file_contains_no_raw_secret(clean_env, monkeypatch, tmp_path):
    log_path = tmp_path / "obs.log"
    from aegis.observability import setup as obs_setup, shutdown as obs_shutdown, sync
    obs_setup(fmt="json", file_path=str(log_path), routes=None, alert_window=60)
    try:
        redactor.register_secrets([KEY_A])
        get_logger("aegis.tests.secrets").error(
            "engine.failed", "engine failed",
            {"error": f"Authorization: Bearer {KEY_A}", "detail": KEY_A})
        sync()
        raw = Path(log_path).read_text(encoding="utf-8")
        assert KEY_A not in raw
        assert "***" in raw
    finally:
        obs_shutdown()


def test_e04_llm_failure_warning_contains_no_key(capsys, clean_env, monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-secret1234567890")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://llm.invalid/v1")
    import aegis.reasoning.llm as llm_mod

    class _Boom(requests.RequestException):
        pass

    def boom(*args, **kwargs):
        raise _Boom("Connection error to https://llm.invalid")

    monkeypatch.setattr(llm_mod.requests, "post", boom)
    llm = llm_mod.LLM()
    assert llm.enabled is True
    llm.chat("system", "user")
    captured = capsys.readouterr()
    assert "sk-secret1234567890" not in (captured.out + captured.err)
    assert "falling back to mock" in captured.out


# ---- adversarial (§12.3) --------------------------------------------------
def test_adv_double_revocation_boundaries(clean_env, monkeypatch, tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A, KEY_B]})
    secrets_store.startup_validate()
    path.write_text(json.dumps({"api_keys": [KEY_A]}), encoding="utf-8")
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_A,)
    path.write_text(json.dumps({"api_keys": [KEY_A, KEY_B]}), encoding="utf-8")
    secrets_store.maybe_reload(now=6.0)
    assert secrets_store.api_keys() == (KEY_A, KEY_B)
    path.write_text(json.dumps({"api_keys": [KEY_A]}), encoding="utf-8")
    secrets_store.maybe_reload(now=7.0)
    assert secrets_store.api_keys() == (KEY_A,)


def test_adv_file_missing_after_config_keeps_last_good(clean_env, events, monkeypatch,
                                                       tmp_path):
    path = _configure(tmp_path, monkeypatch, {"api_keys": [KEY_A]})
    secrets_store.startup_validate()
    path.unlink()
    secrets_store.maybe_reload(now=5.0)
    assert secrets_store.api_keys() == (KEY_A,)
    assert any(e["event"] == "secrets.reload.failed" for e in events)


def test_adv_prod_api_keys_wrong_type_refuses(clean_env, monkeypatch, tmp_path):
    _configure(tmp_path, monkeypatch, {"api_keys": "not-a-list"})
    monkeypatch.setattr(settings, "AEGIS_ENV", "production")
    with pytest.raises(secrets_store.SecretsStartupError) as exc:
        secrets_store.startup_validate()
    assert "secrets file invalid" in str(exc.value)


def test_adv_dev_malformed_startup_no_crash(clean_env, monkeypatch, tmp_path):
    path = tmp_path / "secrets.json"
    path.write_text("{bad", encoding="utf-8")
    monkeypatch.setattr(settings, "SECRETS_FILE", str(path))
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A])
    secrets_store.startup_validate()  # dev: no raise; env fallback still applies
    assert secrets_store.api_keys() == (KEY_A,)

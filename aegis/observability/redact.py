"""PR-6 observability contract v1 (R-1/R-2): deterministic redaction at the logging boundary.

Fixed mask "***"; idempotent; recursive over dict/list fields to a depth limit; applied to
`msg`, `fields`, and exception/error strings before a record is formatted or queued.
Deny-listed field keys are masked regardless of value; value patterns mask known secret
shapes (Bearer tokens, Authorization headers, sk- provider keys, AEGIS_LLM_API_KEY /
AEGIS_DVWA_PASS / AEGIS_API_KEYS / AEGIS_DVWA_USER env dumps).

PR-SEC-03 (secrets_rotation_contract_v1.md §9.1): `register_secrets` masks arbitrary
currently-active secret VALUES (and everything revoked during the process run — the mask
set is monotonic) wherever they appear, closing the gap for non-`sk-`-shaped keys. Applied
at the logging boundary only; never to reports, session data, or assessed content.
"""
import re

MASK = "***"
_MAX_DEPTH = 8

DENY_KEYS = frozenset({
    "authorization", "api_key", "apikey", "token", "access_token", "secret",
    "password", "pass", "passwd", "pwd", "cookie", "session_key",
    "x_api_key", "x_auth_token",
})

_PATTERNS = [
    re.compile(r"(Authorization\s*:\s*)(?:Bearer\s+)?\S+", re.IGNORECASE),
    re.compile(r"(Bearer\s+)\S+", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(AEGIS_LLM_API_KEY\s*=\s*)\S+"),
    re.compile(r"(AEGIS_DVWA_PASS\s*=\s*)\S+"),
    re.compile(r"(AEGIS_API_KEYS\s*=\s*)\S+"),
    re.compile(r"(AEGIS_DVWA_USER\s*=\s*)\S+"),
]


def _apply_static(text):
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) + MASK) if m.lastindex else MASK, text)
    return text


class Redactor:
    """Deterministic, recursive (depth-limited), idempotent field/text redaction."""

    def __init__(self):
        self._secret_values = set()
        self._secret_pattern = None

    def register_secrets(self, values):
        """Mask the given active secret values wherever they appear in logs.

        Additive and monotonic within the process (a value stays masked after revocation),
        so a rotated-out credential that surfaces in buffered/old lines is still masked."""
        added = False
        for value in values:
            if isinstance(value, str) and value:
                self._secret_values.add(value)
                added = True
        if added:
            self._rebuild_secret_pattern()

    def clear_secrets(self):
        """Test helper: drop registered secret values (state is process-local)."""
        self._secret_values.clear()
        self._secret_pattern = None

    def _rebuild_secret_pattern(self):
        if not self._secret_values:
            self._secret_pattern = None
            return
        ordered = sorted(self._secret_values, key=len, reverse=True)
        self._secret_pattern = re.compile("|".join(re.escape(v) for v in ordered))

    def _mask_text(self, text):
        text = _apply_static(text)
        if self._secret_pattern is not None:
            text = self._secret_pattern.sub(MASK, text)
        return text

    def redact_text(self, value):
        if not isinstance(value, str):
            return value
        return self._mask_text(value)

    def redact(self, value, key=None, depth=0):
        if depth > _MAX_DEPTH:
            return MASK
        if key is not None and isinstance(key, str) and key.lower() in DENY_KEYS:
            return MASK
        if isinstance(value, str):
            return self._mask_text(value)
        if isinstance(value, dict):
            return {k: self.redact(v, key=k, depth=depth + 1) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.redact(v, key=key, depth=depth + 1) for v in value]
        return value


redactor = Redactor()

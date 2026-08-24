import requests

from config import settings
from aegis import ui
from aegis import secrets as secrets_store
from aegis.observability import get_logger

_log = get_logger(__name__)


def _extract_content(data):
    """Safely extract assistant text from an OpenAI-compatible chat completion.

    Raises KeyError/IndexError/TypeError/ValueError on any malformed payload so
    the caller can fall back to MockReasoner.  Never logs API keys.
    """
    choices = data["choices"]
    message = choices[0]["message"]
    content = message["content"]
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty or non-string content")
    return content.strip()


class LLM:
    def __init__(self):
        self.enabled = self._probe()
        if not self.enabled:
            _log.info("llm.offline",
                      f"No reachable LLM ({settings.LLM_PROVIDER} @ {settings.LLM_BASE_URL})"
                      " - running in OFFLINE MOCK MODE.")

    def _probe(self):
        if settings.LLM_PROVIDER == "ollama":
            return _server_reachable(settings.LLM_BASE_URL, settings.LLM_MODEL)
        return bool(secrets_store.llm_key())

    def chat(self, system, user, max_tokens=1200):
        if not self.enabled:
            return MockReasoner().respond(system, user)
        headers = {}
        key = secrets_store.llm_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        try:
            resp = requests.post(
                f"{settings.LLM_BASE_URL}/chat/completions",
                headers=headers,
                json={
                    "model": settings.LLM_MODEL,
                    "temperature": settings.LLM_TEMPERATURE,
                    "max_tokens": max_tokens,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
                timeout=120,
            )
            resp.raise_for_status()
            return _extract_content(resp.json())
        except requests.RequestException as exc:
            ui.warn(f"LLM call failed ({exc}) - falling back to mock.")
            _log.warning("llm.failed", "llm failed",
                         {"provider": settings.LLM_PROVIDER, "model": settings.LLM_MODEL})
            return MockReasoner().respond(system, user)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            ui.warn(f"LLM response malformed ({exc}) - falling back to mock.")
            _log.warning("llm.malformed", "llm returned malformed payload",
                         {"provider": settings.LLM_PROVIDER, "model": settings.LLM_MODEL})
            return MockReasoner().respond(system, user)


def _server_reachable(base_url, model):
    try:
        resp = requests.get(f"{base_url}/models", timeout=8)
        if resp.status_code != 200:
            return False
        names = [m.get("id", "") for m in resp.json().get("data", [])]
        if not names:
            return False
        if model not in names and not any(model.split(":")[0] in n for n in names):
            ui.warn(f"Model '{model}' not found in Ollama - available: {', '.join(names[:5])}")
        return True
    except requests.RequestException:
        return False


class MockReasoner:
    def respond(self, system, user):
        if "attack path" in system.lower():
            return (
                "Attack path analysis:\n"
                "1. An exposed service acts as the entry point.\n"
                "2. It reveals version details an attacker uses to pick a known exploit.\n"
                "3. The exploit yields initial access, then lateral movement to internal data.\n"
                "Remediation order: patch the entry point first, then harden the exposed service."
            )
        if "explain" in system.lower():
            return (
                "Plain-language explanation:\n"
                "Think of your website like a house. This finding means one of your doors "
                "locks a little looser than it should. A thief (attacker) can shake it harder "
                "to get in. We recommend replacing that lock — the command is in the report."
            )
        if "risk" in system.lower():
            return "Risk summary generated from severity data (mock mode)."
        return "Offline mock response — add an LLM API key to .env for full reasoning."

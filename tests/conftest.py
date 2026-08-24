"""pytest scaffolding (R1 precursor sub-step, per CR1 proposal section 6).

Hermetic LLM: force offline env BEFORE any AEGIS/config imports so that a
real .env with a live OpenRouter key never leaks into the test suite.
"""
import os
import sys
from pathlib import Path

# --- Force offline LLM environment BEFORE anything else ----------------------
# Must override both absent and present values (the user's .env may contain a
# real key).  setdefault() is NOT sufficient because load_dotenv() in
# config/settings.py can overwrite it.  Direct assignment wins.
os.environ["AEGIS_LLM_PROVIDER"] = "openai"
os.environ["AEGIS_LLM_API_KEY"] = ""
os.environ["AEGIS_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
os.environ["AEGIS_SECRETS_FILE"] = ""

import pytest  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aegis.web.driver import REGISTRY  # noqa: E402


@pytest.fixture(autouse=True)
def _hermetic_registry():
    """Isolate every test from the live data/sessions directory and any sessions a
    previous test started, so no test ever triggers a real scan."""
    REGISTRY.sessions = {}
    yield
    REGISTRY.sessions = {sid: s for sid, s in REGISTRY.sessions.items()
                         if s.state in ("pending", "running")}

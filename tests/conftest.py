"""pytest scaffolding (R1 precursor sub-step, per CR1 proposal §6)."""
import os
import sys
from pathlib import Path

import pytest

# Hermetic tests: avoid the LLM reachability probe (network) at import time.
os.environ.setdefault("AEGIS_LLM_PROVIDER", "openai")
os.environ.setdefault("AEGIS_LLM_API_KEY", "")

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

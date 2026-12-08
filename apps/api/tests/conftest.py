import os
import sys
import tempfile
from pathlib import Path

# Tests never write into the real var/state folder.
os.environ.setdefault("STATE_DIR", tempfile.mkdtemp(prefix="lab-state-"))
# Tests run the open demo mode unless a test turns it off; plain http test client.
os.environ.setdefault("DEMO", "1")
os.environ.setdefault("COOKIE_SECURE", "0")
# Existing tests pin the approved texts; tests of the simulated provider turn it on themselves.
os.environ.setdefault("AI_PROVIDER", "off")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402


@pytest.fixture
def recs():
    from lab import content
    from lab.ingest import load_all
    return load_all(content.DATA)


@pytest.fixture()
def accounts(monkeypatch):
    """Teacher accounts instead of the open demo mode."""
    monkeypatch.setenv("DEMO", "0")
    yield

import shutil
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web"))

FULL_ACCESS = {
    "subject": "user-1", "username": "tester", "name": "Test User",
    "roles": [{"key": "tester", "label": "Testeur"}], "department": None,
    "permissions": [{"key": key, "label": key, "scope": "all", "scope_label": "tous les départements"}
                    for key in ("projection:read", "scenario:create", "scenario:submit", "scenario:decide",
                                "reconciliation:publish", "reconciliation:read", "salary:read")],
}


@pytest.fixture
def store():
    path = ROOT / "web" / ".test-data" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path)


@pytest.fixture(autouse=True)
def default_identity(request, monkeypatch):
    """Front tests mock single API calls; identity (/me) is faked unless the real API is wired in."""
    if request.module.__name__.endswith("test_api_integration"):
        return
    from nature30 import api
    monkeypatch.setattr(api, "me", lambda token=None: FULL_ACCESS)

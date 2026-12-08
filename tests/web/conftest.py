import shutil
import uuid
from pathlib import Path

import pytest


@pytest.fixture
def store():
    root = Path(__file__).resolve().parents[2]
    path = root / "web" / ".test-data" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path)

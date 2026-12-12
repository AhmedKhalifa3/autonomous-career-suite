import pytest

import main


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Keep a developer's .env out of the tests and never reuse a logged-in Overleaf session."""
    for var in ("OVERLEAF_SESSION", "OVERLEAF_SESSION_COOKIE", "OVERLEAF_PROJECT_ID", "CANDIDATE_NAME",
                "USER_NAME", "NAME", "CV_NAMING_TEMPLATE", "MAX_FILENAME_LENGTH",
                "CV_BACKEND", "TEX_ENGINE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(main, "_cached_api", None)

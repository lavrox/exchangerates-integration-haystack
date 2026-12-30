import pytest

KEY = "test-key-not-real"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("EXCHANGERATES_API_KEY", KEY)
    monkeypatch.setattr("time.sleep", lambda s: None)

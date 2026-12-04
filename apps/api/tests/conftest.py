import pytest

from heckle.core.ids import new_id


@pytest.fixture(autouse=True)
def redis_namespace(monkeypatch):
    monkeypatch.setenv("REDIS_KEY_PREFIX", f"{new_id('test')}:")


@pytest.fixture(autouse=True)
def test_environment(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "test")

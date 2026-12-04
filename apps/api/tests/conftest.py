import os

import pytest
from pydantic import AliasChoices, AliasPath

from heckle.core.config import Settings
from heckle.core.ids import new_id


def pytest_configure(config: pytest.Config) -> None:
    patch = pytest.MonkeyPatch()
    config.add_cleanup(patch.undo)
    patch.setitem(Settings.model_config, "env_file", None)

    settings_keys = {*Settings.model_fields, "port"}
    for field in Settings.model_fields.values():
        alias = field.validation_alias
        if isinstance(alias, str):
            settings_keys.add(alias.lower())
        elif isinstance(alias, AliasPath):
            settings_keys.add(alias.path[0].lower())
        elif isinstance(alias, AliasChoices):
            settings_keys.update(path[0].lower() for path in alias.convert_to_aliases())

    for key in tuple(os.environ):
        if key.lower() in settings_keys or key.lower().startswith("heckle_"):
            patch.delenv(key)
    patch.setenv("ENVIRONMENT", "test")


@pytest.fixture(autouse=True)
def redis_namespace(monkeypatch):
    monkeypatch.setenv("REDIS_KEY_PREFIX", f"{new_id('test')}:")

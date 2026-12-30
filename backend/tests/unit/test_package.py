import os
import importlib

import pytest

SUBPACKAGES = ["api", "worker", "agents", "services", "db", "db.models"]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    module = importlib.import_module(f"agent_room.{name}")

    assert module.__name__ == f"agent_room.{name}"

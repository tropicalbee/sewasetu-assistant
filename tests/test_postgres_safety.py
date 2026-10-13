"""Pure preflight tests: importing manual PG gates never connects to a DB."""
from pathlib import Path

import pytest

from tests.integration.postgres import ROOT, _scratch_temp


def test_postgres_gate_requires_explicit_scratch_directory():
    with pytest.raises(ValueError):
        _scratch_temp(None)


@pytest.mark.parametrize("target", [ROOT, ROOT / "src", ROOT / "local-data"])
def test_postgres_gate_rejects_workspace_and_source_directories(target):
    with pytest.raises(ValueError):
        _scratch_temp(str(target))


def test_postgres_gate_rejects_existing_test_directory(tmp_path):
    with pytest.raises(ValueError):
        _scratch_temp(str(tmp_path))


def test_postgres_gate_accepts_new_workspace_scratch_directory(tmp_path):
    fresh = tmp_path / "fresh-postgres-run"
    assert _scratch_temp(str(fresh)) == fresh.resolve()
    assert not fresh.exists(), "Pure preflight must not create or delete anything."

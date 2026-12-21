"""The generated project's own gates pass on a freshly rendered repository.

These assert against the generated project's public commands rather than
against the internals of its scripts. If `make unit` passes in a rendered
project, the build, publication, locking and cleanup machinery the template
ships is working as delivered.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from pytest_copier.plugin import CopierFixture

from tests.helpers import render, tool_available


@pytest.mark.slow
def test_generated_unit_suite_passes(tmp_path: Path, copier: CopierFixture) -> None:
    """`make unit` covers the build scripts with no network or container."""
    project = render(tmp_path, copier)
    project.run("make unit")


@pytest.mark.slow
@pytest.mark.skipif(
    not tool_available("shellcheck"), reason="shellcheck is not installed"
)
def test_generated_shell_is_clean(tmp_path: Path, copier: CopierFixture) -> None:
    """Every generated shell script passes shellcheck at style severity."""
    project = render(tmp_path, copier)
    scripts = sorted(
        str(path.relative_to(project.path)) for path in Path(project.path).rglob("*.sh")
    )
    assert scripts, "no shell scripts were generated"
    result = subprocess.run(
        ["shellcheck", "-x", "-S", "style", *scripts],
        cwd=project.path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.skipif(not tool_available("tmt"), reason="tmt is not installed")
def test_generated_tmt_metadata_is_valid(tmp_path: Path, copier: CopierFixture) -> None:
    """`tmt lint` accepts the generated plans and test metadata."""
    project = render(tmp_path, copier)
    result = subprocess.run(
        ["tmt", "lint"],
        cwd=project.path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.skipif(
    not tool_available("actionlint"), reason="actionlint is not installed"
)
def test_generated_workflows_are_valid(tmp_path: Path, copier: CopierFixture) -> None:
    """`actionlint` accepts the generated workflows."""
    project = render(tmp_path, copier)
    workflows = sorted(
        str(path.relative_to(project.path))
        for path in (Path(project.path) / ".github/workflows").glob("*.yml")
    )
    result = subprocess.run(
        ["actionlint", *workflows],
        cwd=project.path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.skipif(not tool_available("python3"), reason="python3 is not installed")
def test_generated_model_check_is_seeded(tmp_path: Path, copier: CopierFixture) -> None:
    """The bounded check prints its seed, so a failure can be reproduced."""
    project = render(tmp_path, copier)
    result = subprocess.run(
        [shutil.which("python3") or "python3", "scripts/tests/model_check.py"],
        cwd=project.path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "model check: seed=" in result.stdout, "model checker must print its seed"
    assert "MODEL CHECK OK" in result.stdout, "model checker must report success"

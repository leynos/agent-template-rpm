"""Reject unusable answers and propagate failures in generated commands.

Fixtures exercise epoch and target selection validators in copier.yaml.
Command stubs check make checksum cleanup and the generated release
workflow’s handling of errors when copying RPMs.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml
from pytest_copier.plugin import CopierFixture

from tests.helpers import read, render


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"package_epoch": -1}, "Epoch must be non-negative"),
        ({"target_fedora": False, "target_rocky": False}, "Enable at least one"),
    ],
)
def test_invalid_answers(
    tmp_path: Path, copier: CopierFixture, answers: dict[str, int], message: str
) -> None:
    """Invalid answers must fail before rendering a spec or workflow."""
    with pytest.raises(ValueError, match=message):
        render(tmp_path, copier, **answers)


@pytest.mark.parametrize("failure", ["curl", "sha256sum", "none"])
def test_checksum_cleanup(tmp_path: Path, copier: CopierFixture, failure: str) -> None:
    """Download and digest failures leave neither a file nor a false success."""
    project = render(tmp_path, copier)
    scratch = tmp_path / "temporary files"
    scratch.mkdir()
    for command in ("curl", "sha256sum"):
        stub = tmp_path / command
        body = "exit 0" if command == "curl" else "echo 'digest  archive'"
        if command == failure:
            body = "exit 1"
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    result = subprocess.run(
        ["make", "checksum"],
        cwd=project.path,
        env=os.environ | {"TMPDIR": str(scratch), "PATH": f"{tmp_path}:/usr/bin:/bin"},
        text=True,
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == (failure == "none"), result.stderr
    assert ("digest" in result.stdout) == (failure == "none"), result.stdout
    assert not list(scratch.iterdir()), "checksum left temporary files"


def test_release_copy_failure(tmp_path: Path, copier: CopierFixture) -> None:
    """A failed sibling copy stops release collection before the manifest."""
    project = render(tmp_path, copier)
    workflow = yaml.safe_load(read(project, ".github/workflows/release.yml"))
    steps = workflow["jobs"]["release"]["steps"]
    collect = next(
        step for step in steps if step.get("name") == "Collect release assets"
    )
    artifacts = tmp_path / "dist-artifacts"
    artifacts.mkdir()
    (artifacts / "good.rpm").touch()
    (artifacts / "blocked.rpm").touch()
    assets = tmp_path / "assets"
    (assets / "blocked.rpm").mkdir(parents=True)
    result = subprocess.run(
        ["bash", "-e", "-c", collect["run"]], cwd=tmp_path, check=False
    )
    assert (assets / "good.rpm").is_file(), "fixture did not copy a valid sibling"
    assert result.returncode != 0, "release collection masked a copy error"
    assert not (assets / "SHA256SUMS").exists(), "partial manifest published"

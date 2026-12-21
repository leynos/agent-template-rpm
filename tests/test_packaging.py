"""Reject unusable answers and propagate failures in generated commands.

Fixtures exercise epoch and target selection validators in copier.yaml.
Command stubs check make checksum cleanup and the generated release
workflow’s asset collection, checksum verification and release flags.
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


def _release_step(tmp_path: Path, copier: CopierFixture, name: str) -> str:
    """Read an executable step from the rendered release job."""
    project = render(tmp_path, copier)
    workflow = yaml.safe_load(read(project, ".github/workflows/release.yml"))
    steps = workflow["jobs"]["release"]["steps"]
    return next(str(step["run"]) for step in steps if step.get("name") == name)


def test_release_copy_failure(tmp_path: Path, copier: CopierFixture) -> None:
    """A failed sibling copy stops release collection before the manifest."""
    collect = _release_step(tmp_path, copier, "Collect release assets")
    artifacts = tmp_path / "dist-artifacts"
    artifacts.mkdir()
    (artifacts / "good.rpm").touch()
    (artifacts / "blocked.rpm").touch()
    assets = tmp_path / "assets"
    (assets / "blocked.rpm").mkdir(parents=True)
    result = subprocess.run(["bash", "-e", "-c", collect], cwd=tmp_path, check=False)
    assert (assets / "good.rpm").is_file(), "fixture did not copy a valid sibling"
    assert result.returncode != 0, "release collection masked a copy error"
    assert not (assets / "SHA256SUMS").exists(), "partial manifest published"


def test_release_manifest_verifies_downloads(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """The downloaded manifest verifies bare RPM names and detects corruption."""
    collect = _release_step(tmp_path, copier, "Collect release assets")
    paths = ("fedora/widget.rpm", "rocky/srpm/widget.src.rpm")
    for relative in paths:
        rpm = tmp_path / "dist-artifacts" / relative
        rpm.parent.mkdir(parents=True)
        rpm.write_text(relative)
    subprocess.run(["bash", "-e", "-c", collect], cwd=tmp_path, check=True)
    assets = tmp_path / "assets"
    manifest = assets / "SHA256SUMS"
    assert manifest.is_file(), "Release collection omitted the checksum manifest"
    names = [line.split(maxsplit=1)[1] for line in manifest.read_text().splitlines()]
    assert sorted(names) == sorted(Path(path).name for path in paths), names
    verify = ["sha256sum", "-c", "SHA256SUMS"]
    subprocess.run(verify, cwd=assets, check=True)
    (assets / "widget.rpm").write_bytes(b"corrupted")
    result = subprocess.run(verify, cwd=assets, check=False)
    assert result.returncode != 0, "The corrupted download passed verification"


@pytest.mark.parametrize(
    ("tag", "prerelease"),
    [
        ("v1.0.0-rc1", True),
        ("1.0.0-alpha.1", True),
        ("1.0.0-beta", True),
        ("1.0.0-pre2", True),
        ("v1.0.0", False),
        ("v1.0.0-source", True),
    ],
)
def test_release_flags(
    tmp_path: Path, copier: CopierFixture, tag: str, prerelease: bool
) -> None:
    """Record the exact gh arguments without contacting GitHub."""
    create = _release_step(tmp_path, copier, "Create release")
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/bash\nprintf '%s\\n' \"$@\" > arguments\n")
    gh.chmod(0o755)
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "widget.rpm").touch()
    (assets / "SHA256SUMS").touch()
    subprocess.run(
        ["/bin/bash", "-e", "-c", create],
        cwd=tmp_path,
        env={"PATH": str(tmp_path), "GITHUB_REF_NAME": tag},
        check=True,
    )
    args = (tmp_path / "arguments").read_text().splitlines()
    assert args[:3] == ["release", "create", tag], args
    assert args.count("--prerelease") == int(prerelease), args
    assert args[-2:] == ["assets/widget.rpm", "assets/SHA256SUMS"], args

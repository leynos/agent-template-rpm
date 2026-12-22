"""Build diagnostics preserve values containing shell punctuation.

A curl stub drives template/scripts/build-rpm.sh.jinja after rendering.
The failure occurs before Podman starts. Parsing target, build_id,
elapsed_seconds and detail checks the contract with CI log consumers.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

from pytest_copier.plugin import CopierFixture

from tests.helpers import render


def test_diagnostic_fields_preserve_spaces_and_quotes(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """A failed download retains a complete target and error field."""
    project = render(tmp_path, copier)
    root = Path(project.path)
    curl = root / "curl-stub"
    curl.write_text(
        "#!/bin/bash\nprintf '%s' 'failure with \"quotes\" and spaces' >&2\nexit 22\n"
    )
    curl.chmod(0o755)
    result = subprocess.run(
        ["bash", "scripts/build-rpm.sh", "fixture", "dist/test target"],
        cwd=root,
        env=os.environ
        | {"CURL": str(curl), "BUILD_ID": "probe", "BUILD_ELAPSED_SECONDS": "17"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, "The failed download must fail the build"
    events = [
        dict(field.split("=", 1) for field in shlex.split(line)[1:])
        for line in result.stdout.splitlines()
        if line.startswith("build_event ")
    ]
    assert events, "The failed download must emit build events"
    assert all(event["target"] == "test target" for event in events), result.stdout
    assert all(
        event["elapsed_seconds"] == "17" and event["build_id"] == "probe"
        for event in events
    ), result.stdout
    failure = next(event for event in events if event["event"] == "build_failed")
    assert 'failure with "quotes" and spaces' in failure["detail"], result.stdout


def test_release_timeout_reports_the_failed_build(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """A stub exiting after announcement leaves no peer for release."""
    root = Path(render(tmp_path, copier).path)
    suite = root / "scripts/tests/test-build-rpm.sh"
    marker = "if [[ -n ${PODMAN_STUB_WAIT_FIFO:-} ]]; then"
    assert marker in suite.read_text(), "Missing container wait fixture"
    suite.write_text(
        suite.read_text().replace(
            marker, marker + "\n    echo early-container-exit >&2\n    exit 42"
        )
    )
    result = subprocess.run(
        ["bash", str(suite)],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode != 0, "A missing release reader must fail the harness"
    assert "wait.fifo" in result.stderr, result.stderr
    assert "early-container-exit" in result.stderr, result.stderr


def test_clean_recovery_boundaries(tmp_path: Path, copier: CopierFixture) -> None:
    """Recovery copies survive outside both cleaned trees and inside locks."""
    root = Path(render(tmp_path, copier).path)
    for folder in ("dist", ".build/staging", ".build/locks", "external"):
        (root / folder / "set.previous").mkdir(parents=True)
    subprocess.run(
        ["bash", "scripts/clean.sh"],
        cwd=root,
        env={"PATH": "/usr/bin:/bin"},
        check=True,
    )
    remaining = {str(path.relative_to(root)) for path in root.rglob("set.previous")}
    assert remaining == {".build/locks/set.previous", "external/set.previous"}, (
        remaining
    )

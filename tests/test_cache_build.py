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

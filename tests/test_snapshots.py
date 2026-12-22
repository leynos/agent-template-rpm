"""Focused snapshots preserve generated spec variants and build diagnostics.

The pytest-copier and temporary-directory fixtures use ``tests.helpers.render``
and ``read`` to compare build-system, epoch and architecture output with the
fixtures under ``tests/snapshots``. An executed build with local command stubs
checks event order and field keys while removing variable identifiers and
elapsed times from the comparison.
"""

from __future__ import annotations

import hashlib
import shlex
import subprocess
from pathlib import Path

import pytest
from pytest_copier.plugin import CopierFixture

from tests.helpers import read, render

SNAPSHOTS = Path(__file__).with_name("snapshots")


@pytest.mark.parametrize("build_system", ["autotools", "cmake", "meson", "custom"])
@pytest.mark.parametrize("variant", [(False, 0), (False, 2), (True, 0), (True, 2)])
def test_spec_snapshot(
    tmp_path: Path,
    copier: CopierFixture,
    build_system: str,
    variant: tuple[bool, int],
) -> None:
    """Pin variant-dependent metadata, build instructions and changelog identity."""
    noarch, epoch = variant
    project = render(
        tmp_path,
        copier,
        build_system=build_system,
        is_noarch=noarch,
        package_epoch=epoch,
    )
    name = f"{build_system}-{'noarch' if noarch else 'arch'}-epoch{epoch}.spec"
    spec = read(project, "widget-tools.spec")
    metadata = [
        line
        for line in spec.splitlines()
        if line.startswith(("Epoch:", "BuildArch:", "BuildRequires:"))
    ]
    build = spec.split("%build\n", 1)[1].split("%files", 1)[0].strip()
    changelog = spec.split("%changelog\n", 1)[1].strip()
    actual = "\n".join(metadata) + f"\n%build\n{build}\n%changelog\n{changelog}\n"
    assert actual == (SNAPSHOTS / name).read_text(), (
        "snapshot differs from the generated variant"
    )


def test_build_event_snapshot(tmp_path: Path, copier: CopierFixture) -> None:
    """An executed download and publication retain event order and field keys."""
    project = render(tmp_path, copier)
    root = Path(project.path)
    fixture = root / "fixture"
    fixture.write_bytes(b"upstream release fixture\n")
    curl = root / "curl-stub"
    curl.write_text(
        "#!/bin/bash\nset -eu\nwhile [[ $1 != -o ]]; do shift; done\n"
        'cp "$FIXTURE" "$2"\n'
    )
    podman = root / "podman-stub"
    podman.write_text(
        '#!/bin/bash\nset -eu\nfor arg in "$@"; do\n'
        'case "$arg" in *:/out:z) out=${arg%:/out:z};; esac\ndone\n'
        'mkdir -p "$out/srpm"\n'
        'touch "$out/widget.rpm" "$out/srpm/widget.src.rpm"\n'
    )
    curl.chmod(0o755)
    podman.chmod(0o755)
    result = subprocess.run(
        ["bash", "scripts/build-rpm.sh", "fixture-image", "dist/fixture"],
        cwd=root,
        env={
            "PATH": "/usr/bin:/bin",
            "CURL": str(curl),
            "PODMAN": str(podman),
            "FIXTURE": str(fixture),
            "TARBALL_URL": "https://example.invalid/release?token=never-record-this",
            "TARBALL_SHA256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        },
        text=True,
        capture_output=True,
        check=True,
    )
    records = []
    for line in result.stdout.splitlines():
        if line.startswith("build_event "):
            fields = shlex.split(line)
            fields = [
                field if field.startswith("event=") else field.split("=", 1)[0]
                for field in fields
            ]
            redactions = {
                "build_id": "build_id=<redacted>",
                "elapsed_seconds": "elapsed_seconds=<redacted>",
            }
            fields = [redactions.get(field, field) for field in fields]
            records.append(" ".join(fields))
    actual = "\n".join(records) + "\n"
    assert "never-record-this" not in result.stdout + result.stderr, (
        "diagnostics must not expose the download token"
    )
    assert actual == (SNAPSHOTS / "build-events.txt").read_text(), (
        "snapshot differs from the generated variant"
    )

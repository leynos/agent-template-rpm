"""Properties of the generated build script that must not regress.

These are the invariants the source project earned the hard way: a URL that
may carry a token never reaches the log, failures are never masked, and the
package identity is threaded consistently through the scripts that assert on
it.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from pytest_copier.plugin import CopierFixture

from tests.helpers import read, render


def test_static_guard_against_or_true(tmp_path: Path, copier: CopierFixture) -> None:
    """Static guard for literal ``|| true`` alongside runtime failure tests."""
    project = render(tmp_path, copier)
    for relative_path in (
        "scripts/build-rpm.sh",
        "scripts/lib/fetch.bash",
        "scripts/lib/container.bash",
        "scripts/lib/publish.bash",
        "scripts/lib/diagnostics.bash",
        "scripts/clean.sh",
        "tests/smoke/test.sh",
        "tests/upgrade/test.sh",
        "tests/rpmlint/test.sh",
    ):
        for line in read(project, relative_path).splitlines():
            if "|| true" not in line or line.strip().startswith("#"):
                continue
            pytest.fail(f"{relative_path}: masked failure: {line.strip()}")


@pytest.mark.slow
def test_the_archive_extension_is_threaded_through(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Choosing a different archive format renames the tarball everywhere."""
    project = render(
        tmp_path,
        copier,
        source_archive_extension="tar.gz",
        source_url=(
            "https://github.com/example/widget-tools/releases/download/"
            "3.2.1/widget-tools-3.2.1.tar.gz"
        ),
    )
    result = subprocess.run(
        ["make", "unit"], cwd=project.path, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    _check_download(
        Path(project.path),
        "3.2.1",
        "widget-tools-3.2.1.tar.gz",
        "https://github.com/example/widget-tools/releases/download/3.2.1/widget-tools-3.2.1.tar.gz",
    )


def _check_download(root: Path, version: str, archive: str, url: str) -> None:
    """Capture curl arguments without fetching an upstream archive."""
    curl = root / "curl-probe"
    curl.write_text("""#!/bin/bash
set -eu
[[ $* == *"--connect-timeout 15 --max-time 300 --retry 2"* ]]
while [[ $1 != -o ]]; do shift; done
printf '%s\\n' "$2" "$3" > download
exit 22
""")
    curl.chmod(0o755)
    result = subprocess.run(
        ["bash", "scripts/build-rpm.sh", "fixture", "dist/probe"],
        cwd=root,
        env=os.environ | {"VERSION": version, "CURL": str(curl)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, "A failed curl probe must stop the build"
    destination, actual_url = (root / "download").read_text().splitlines()
    assert Path(destination).name.rsplit(".", 1)[0] == archive, destination
    assert actual_url == url, actual_url


def test_the_build_script_substitutes_its_own_version_into_the_url(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Bumping VERSION alone changes what is fetched, with no second edit."""
    project = render(tmp_path, copier)
    _check_download(
        Path(project.path),
        "3.2.2",
        "widget-tools-3.2.2.tar.xz",
        "https://github.com/example/widget-tools/releases/download/3.2.2/widget-tools-3.2.2.tar.xz",
    )


def test_generated_suite_checks_runtime_build_failures(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """The generated build cases exercise checksum, publication and redaction."""
    project = render(tmp_path, copier)
    result = subprocess.run(
        ["bash", "scripts/tests/test-build-rpm.sh"],
        cwd=project.path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for case in (
        "refuses to build without an upstream checksum",
        "keeps a secret-bearing tarball URL out of the build log",
        "rolls back the previous output when fallback promotion fails",
        "preserves the previous output when rollback itself fails",
    ):
        assert f"- {case}\n" in result.stdout
    assert "BUILD-RPM UNIT TESTS OK (" in result.stdout


@dataclass(frozen=True)
class InstalledPackage:
    """Describe the files on disk and the RPM query and verification results."""

    files: tuple[str, ...] = ("payload",)
    evr: str = "3.2.1-1"
    verify_status: int = 0
    verify_output: str = ""


def _run_smoke_test(
    project_path: Path,
    tmp_path: Path,
    states: tuple[tuple[str, str, str], ...],
    package: InstalledPackage,
) -> subprocess.CompletedProcess[str]:
    """Run the rendered smoke script against a small rpm-query fixture."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "evr").write_text(package.evr)
    (tmp_path / "verify-output").write_text(package.verify_output)
    (tmp_path / "verify-status").write_text(str(package.verify_status))
    states_file = tmp_path / "rpm-states"
    installed_root = tmp_path / "installed"
    states_file.write_text(
        "".join(
            f"{installed_root / relative}|{state}|{flags}\n"
            for relative, state, flags in states
        ),
        encoding="utf-8",
    )
    for relative in package.files:
        file_path = installed_root / relative
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.touch()
    rpm = bin_dir / "rpm"
    rpm.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
case ${1:-} in
    -q)
        if [[ ${2:-} == --qf && ${3:-} == '%{EVR}' ]]; then
            cat "$FIXTURES/evr"
        else
            cat "${RPM_TEST_STATES}"
        fi
        ;;
    -V)
        cat "$FIXTURES/verify-output"
        exit "$(cat "$FIXTURES/verify-status")" ;;
    -ql) cut -d'|' -f1 "${RPM_TEST_STATES}" ;;
    *) exit 2 ;;
esac
""",
        encoding="utf-8",
    )
    rpm.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "RPM_TEST_STATES": str(states_file),
        "FIXTURES": str(tmp_path),
    }
    return subprocess.run(
        ["bash", "tests/smoke/test.sh"],
        cwd=project_path,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )


@pytest.mark.parametrize(
    ("path", "state"),
    [
        ("usr/bin/widget-tools", "normal"),
        ("usr/share/man/widget.1", "not installed"),
    ],
)
def test_smoke_requires_an_installed_file(
    tmp_path: Path, copier: CopierFixture, path: str, state: str
) -> None:
    """Fail on missing payloads and on packages with no checkable files."""
    project = render(tmp_path, copier)
    result = _run_smoke_test(
        project.path, tmp_path, ((path, state, ""),), InstalledPackage(files=())
    )
    diagnostics = result.stdout + result.stderr
    assert result.returncode != 0, diagnostics
    assert "SMOKE OK" not in result.stdout, diagnostics
    missing = f"MISSING: {tmp_path}/installed/{path}"
    assert (missing in result.stderr) == (state == "normal"), diagnostics


def test_smoke_ignores_absent_non_normal_files(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Files excluded by rpm policy do not fail the smoke test."""
    project = render(tmp_path, copier)
    result = _run_smoke_test(
        project.path,
        tmp_path,
        (
            ("usr/bin/widget-tools", "normal", ""),
            ("usr/share/man/widget.1", "not installed", ""),
        ),
        InstalledPackage(files=("usr/bin/widget-tools",)),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SMOKE OK (1 installed files checked of 2 owned)" in result.stdout


def _install_container_stubs(tools: Path) -> None:
    """Map the generated Podman command onto a local build tree."""
    tools.mkdir()
    podman = tools / "podman"
    podman.write_text(
        r"""#!/bin/bash
set -eu
for arg in "$@"; do
    case $arg in
        *:/out:z) export OUTPUT=${arg%:/out:z} ;;
        SPEC_FILE=*) export "$arg" ;;
    esac
done
ln -s "$OUTPUT" out
mkdir -p work
touch work/fixture.tar.xz
if [[ $BLOCKED == yes ]]; then mkdir "$OUTPUT/blocked.rpm"; fi
# Map container paths onto the fixture and run the complete inner shell.
command=${!#}
command=${command//\/work/.\/work}
command=${command//\/out/.\/out}
bash -c "$command"
"""
    )
    podman.chmod(0o755)
    for name, body in {
        "curl": 'while [[ $1 != -o ]]; do shift; done; printf fixture > "$2"',
        "dnf": "exit 0",
        "rpmbuild": (
            "mkdir -p work/rpmbuild/{RPMS,SRPMS}\n"
            "touch work/rpmbuild/RPMS/{good,blocked}.rpm "
            "work/rpmbuild/SRPMS/source.src.rpm"
        ),
    }.items():
        tool = tools / name
        tool.write_text(f"#!/bin/bash\nset -eu\n{body}\n")
        tool.chmod(0o755)


@pytest.mark.parametrize("blocked", [False, True])
def test_binary_copy_failure_reaches_the_container(
    tmp_path: Path, copier: CopierFixture, blocked: bool
) -> None:
    """Run the full container command with local mounts and real find and cp."""
    project = render(tmp_path, copier)
    root = Path(project.path)
    tools = tmp_path / "tools"
    _install_container_stubs(tools)
    result = subprocess.run(
        ["bash", "scripts/build-rpm.sh", "fixture", "dist/test"],
        cwd=root,
        env=os.environ
        | {
            "PATH": f"{tools}:/usr/bin:/bin",
            "BLOCKED": "yes" if blocked else "no",
            "TARBALL_SHA256": hashlib.sha256(b"fixture").hexdigest(),
        },
        text=True,
        capture_output=True,
        check=False,
    )
    diagnostics = result.stdout + result.stderr
    output = root / "dist/test"
    if blocked:
        assert result.returncode != 0, diagnostics
        assert "blocked.rpm" in result.stderr, diagnostics
        assert "event=container_build_failed" in result.stdout, diagnostics
        assert not output.exists(), "A partial RPM set was published"
    else:
        assert result.returncode == 0, diagnostics
        assert (output / "good.rpm").is_file(), diagnostics
        assert (output / "blocked.rpm").is_file(), diagnostics


def test_source_name_matches_cache_for_tag_archive(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """A tag archive can have a different basename from the cached source."""
    project = render(
        tmp_path,
        copier,
        source_url="https://example.org/archive/v3.2.1.tar.gz",
        source_archive_extension="tar.gz",
    )
    spec = read(project, "widget-tools.spec")
    source = next(
        line.split()[1] for line in spec.splitlines() if line.startswith("Source0:")
    )
    local = source.replace("%{name}", "widget-tools").replace("%{version}", "3.2.1")
    _check_download(
        Path(project.path), "3.2.1", local, "https://example.org/archive/v3.2.1.tar.gz"
    )
    curl = tmp_path / "curl"
    curl.write_text(
        '#!/bin/bash\nset -eu\nwhile [[ $1 != -o ]]; do shift; done; printf "%s" "$3" > "$2"\n'
    )
    curl.chmod(0o755)
    command = subprocess.run(
        ["make", "checksum"],
        cwd=project.path,
        env=os.environ | {"PATH": f"{tmp_path}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert f"TARBALL_SHA256 for {local}:" in command.stdout, command.stdout
    digest = hashlib.sha256(b"https://example.org/archive/v3.2.1.tar.gz").hexdigest()
    assert digest in command.stdout, "Checksum used the wrong upstream URL"


def test_smoke_accepts_a_dangling_symlink(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """An installed symlink exists even while its target is absent."""
    project = render(tmp_path, copier)
    link = tmp_path / "installed" / "widget-link"
    link.parent.mkdir()
    link.symlink_to("missing-target")
    result = _run_smoke_test(
        project.path,
        tmp_path,
        (("widget-link", "normal", ""),),
        InstalledPackage(files=()),
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_smoke_excludes_normal_ghost_files(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """RPM ghost metadata does not require the payload to create a file."""
    project = render(tmp_path, copier)
    result = _run_smoke_test(
        project.path,
        tmp_path,
        (("payload", "normal", ""), ("ghost-file", "normal", "g")),
        InstalledPackage(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SMOKE OK (1 installed files checked of 2 owned)" in result.stdout


def _install_upgrade_stubs(bin_dir: Path) -> None:
    """Supply candidate queries and record each RPM comparison."""
    bin_dir.mkdir()
    rpm = bin_dir / "rpm"
    rpm.write_text(
        """#!/usr/bin/env python3
import os
import sys
if sys.argv[1] == "--eval":
    expression = sys.argv[2]
    with open(os.environ["COMPARISONS"], "a") as log:
        log.write(expression + "\\n")
    first = expression.split("'")[1]
    second = expression.split("'")[3]
    print(-1 if first < second else 1 if first > second else 0)
elif sys.argv[3] == "%{ARCH}":
    print(os.environ["INSTALLED_ARCH"])
else:
    phase = "AFTER" if os.path.exists(os.environ["UPGRADED"]) else "BEFORE"
    print(os.environ.get(phase, "3.2.1-1"))
"""
    )
    dnf = bin_dir / "dnf"
    dnf.write_text(
        """#!/bin/bash
set -eu
[[ $* != *--archlist* ]]
if [[ $* == *upgrade* ]]; then
    touch "$UPGRADED"
elif [[ $* == *repoquery* ]]; then
    if [[ $INSTALLED_ARCH == noarch ]]; then
        # The repository supplies x86_64 candidates even for noarch installs.
        [[ $* != *--arch=* ]]
    else
        [[ $* == *--arch=x86_64,noarch* ]]
    fi
    if [[ ${QUERY_STATUS:-0} != 0 ]]; then
        echo "repository unavailable" >&2
        exit "$QUERY_STATUS"
    fi
    cat "$CANDIDATES"
fi
"""
    )
    rpm.chmod(0o755)
    dnf.chmod(0o755)


@pytest.mark.parametrize("installed_arch", ["x86_64", "noarch"])
def test_upgrade_compares_each_repository_evr(
    tmp_path: Path, copier: CopierFixture, installed_arch: str
) -> None:
    """Repository candidate branches preserve success and failure outcomes."""
    project = render(tmp_path, copier)
    bin_dir = tmp_path / "bin"
    _install_upgrade_stubs(bin_dir)
    candidates = tmp_path / "candidates"
    comparisons = tmp_path / "comparisons"
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "INSTALLED_ARCH": installed_arch,
        "UPGRADED": str(tmp_path / "upgraded"),
        "CANDIDATES": str(candidates),
        "COMPARISONS": str(comparisons),
    }
    scenarios = (
        ("", 0, 0, 0, "no distribution candidate"),
        ("3.0-1\n", 0, 0, 2, "UPGRADE OK"),
        ("3.2.1-1\n", 0, 1, 2, "does not sort below"),
        ("4.0-1\n", 0, 1, 2, "does not sort below"),
        ("3.0-1\n2.9-1\n", 0, 0, 4, "UPGRADE OK"),
        ("3.0-1\n\n2.9-1\n\n", 0, 0, 4, "UPGRADE OK"),
        ("3.0-1\n4.0-1\n", 0, 1, 4, "does not sort below"),
        ("", 17, 1, 0, "failed with status 17"),
        ("invalid EVR\n", 0, 1, 0, "unexpected repository EVR"),
    )
    for output, query_status, expected_status, count, message in scenarios:
        candidates.write_text(output)
        comparisons.write_text("")
        result = subprocess.run(
            ["bash", "tests/upgrade/test.sh"],
            cwd=project.path,
            env=env | {"QUERY_STATUS": str(query_status)},
            text=True,
            capture_output=True,
            check=False,
        )
        diagnostics = result.stdout + result.stderr
        assert result.returncode == expected_status, diagnostics
        assert message in diagnostics, diagnostics
        assert len(comparisons.read_text().splitlines()) == count, (
            f"Wrong comparison count for candidate output {output!r}"
        )


@pytest.mark.parametrize(
    ("package", "message"),
    [
        (InstalledPackage(evr="2.0-1"), "installed EVR: 2.0-1"),
        (InstalledPackage(evr="1:3.2.1-1"), "installed EVR: 1:3.2.1-1"),
        (
            InstalledPackage(verify_status=1, verify_output="S.5....T. /payload"),
            "rpm -V reported drift",
        ),
        (InstalledPackage(verify_status=2), "rpm -V exited with status 2"),
    ],
)
def test_smoke_rejects_bad_install(
    tmp_path: Path, copier: CopierFixture, package: InstalledPackage, message: str
) -> None:
    """Version mismatches, payload drift and verifier errors must fail."""
    project = render(tmp_path, copier)
    result = _run_smoke_test(
        project.path,
        tmp_path,
        (("payload", "normal", ""),),
        package,
    )
    diagnostics = result.stdout + result.stderr
    assert result.returncode == 1, diagnostics
    assert message in diagnostics, diagnostics


@pytest.mark.parametrize("phase", ["BEFORE", "AFTER"])
def test_upgrade_rejects_wrong_evr(
    tmp_path: Path, copier: CopierFixture, phase: str
) -> None:
    """Reject the wrong initial version and a replacement during upgrade."""
    project = render(tmp_path, copier)
    bin_dir = tmp_path / "bin"
    _install_upgrade_stubs(bin_dir)
    marker = tmp_path / "upgraded"
    candidates = tmp_path / "candidates"
    candidates.touch()
    result = subprocess.run(
        ["bash", "tests/upgrade/test.sh"],
        cwd=project.path,
        env=os.environ
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "UPGRADED": str(marker),
            "CANDIDATES": str(candidates),
            "INSTALLED_ARCH": "noarch",
            phase: "4.0-1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    diagnostics = result.stdout + result.stderr
    assert result.returncode == 1, diagnostics
    assert marker.exists() == (phase == "AFTER"), diagnostics
    assert "4.0-1" in diagnostics, diagnostics

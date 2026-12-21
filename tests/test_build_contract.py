"""Properties of the generated build script that must not regress.

These are the invariants the source project earned the hard way: a URL that
may carry a token never reaches the log, failures are never masked, and the
package identity is threaded consistently through the scripts that assert on
it.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from pytest_copier.plugin import CopierFixture

from tests.helpers import read, render


def test_no_command_failure_is_masked(tmp_path: Path, copier: CopierFixture) -> None:
    """`|| true` never guards a command whose failure should fail the build."""
    project = render(tmp_path, copier)
    for relative_path in (
        "scripts/build-rpm.sh",
        "scripts/clean.sh",
        "tests/smoke/test.sh",
        "tests/upgrade/test.sh",
        "tests/rpmlint/test.sh",
    ):
        for line in read(project, relative_path).splitlines():
            if "|| true" not in line or line.strip().startswith("#"):
                continue
            # Counting with find/wc is the one benign use: an empty result is
            # a legitimate answer that the caller then asserts on.
            assert "wc -l" in line, f"{relative_path}: masked failure: {line.strip()}"


def test_package_identity_is_consistent_across_the_suites(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Both host-side suites agree on the tarball and spec names."""
    project = render(tmp_path, copier)
    shell_suite = read(project, "scripts/tests/test-build-rpm.sh")
    model_check = read(project, "scripts/tests/model_check.py")
    assert "widget-tools-3.2.1.tar.xz" in shell_suite
    assert "widget-tools.spec" in shell_suite
    assert 'SPEC_FILE = "widget-tools.spec"' in model_check
    assert 'VERSION = "3.2.1"' in model_check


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
    script = read(project, "scripts/build-rpm.sh")
    assert 'tarball="widget-tools-${version}.tar.gz"' in script
    shell_suite = read(project, "scripts/tests/test-build-rpm.sh")
    assert "export TARBALL='widget-tools-3.2.1.tar.gz'" in shell_suite
    model_check = read(project, "scripts/tests/model_check.py")
    assert 'TARBALL = f"widget-tools-{VERSION}.tar.gz"' in model_check


def test_the_build_script_substitutes_its_own_version_into_the_url(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Bumping VERSION alone changes what is fetched, with no second edit."""
    project = render(tmp_path, copier)
    script = read(project, "scripts/build-rpm.sh")
    url_line = next(
        line for line in script.splitlines() if line.startswith(': "${TARBALL_URL:=')
    )
    assert "${version}" in url_line
    assert "3.2.1" not in url_line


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


def _run_smoke_test(
    project_path: Path,
    tmp_path: Path,
    states: tuple[tuple[str, str, str], ...],
    existing_files: tuple[str, ...],
) -> subprocess.CompletedProcess[str]:
    """Run the rendered smoke script against a small rpm-query fixture."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    states_file = tmp_path / "rpm-states"
    installed_root = tmp_path / "installed"
    states_file.write_text(
        "".join(
            f"{installed_root / relative}|{state}|{flags}\n"
            for relative, state, flags in states
        ),
        encoding="utf-8",
    )
    for relative in existing_files:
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
            printf '3.2.1-1\\n'
        else
            cat "${RPM_TEST_STATES}"
        fi
        ;;
    -V) exit 0 ;;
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
    }
    return subprocess.run(
        ["bash", "tests/smoke/test.sh"],
        cwd=project_path,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )


def test_smoke_fails_when_a_normal_file_is_missing(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """A missing path with normal install state fails the smoke test."""
    project = render(tmp_path, copier)
    result = _run_smoke_test(
        project.path,
        tmp_path,
        (("usr/bin/widget-tools", "normal", ""),),
        (),
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert f"MISSING: {tmp_path}/installed/usr/bin/widget-tools" in result.stderr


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
        ("usr/bin/widget-tools",),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SMOKE OK (1 installed files checked of 2 owned)" in result.stdout


def test_smoke_fails_when_no_normal_file_is_checked(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """A package with no installed normal files fails instead of passing empty."""
    project = render(tmp_path, copier)
    result = _run_smoke_test(
        project.path,
        tmp_path,
        (("usr/share/man/widget.1", "not installed", ""),),
        (),
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "SMOKE OK" not in result.stdout


def test_binary_copy_failure_reaches_the_container(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """One failed copy must fail staging even if another RPM was copied."""
    project = render(tmp_path, copier)
    script = read(project, "scripts/build-rpm.sh")
    copy = next(line for line in script.splitlines() if 'find "${topdir}/RPMS"' in line)
    rpms = tmp_path / "RPMS"
    rpms.mkdir()
    (rpms / "good.rpm").touch()
    (rpms / "blocked.rpm").touch()
    (tmp_path / "out" / "blocked.rpm").mkdir(parents=True)
    result = subprocess.run(
        ["bash", "-c", "topdir=.\n" + copy.replace("/out/", "./out/")],
        cwd=tmp_path,
        check=False,
    )
    assert (tmp_path / "out" / "good.rpm").is_file()
    assert result.returncode != 0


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
    assert f"UPSTREAM_TARBALL := {local}" in read(project, "Makefile")
    assert local in read(project, "scripts/tests/test-build-rpm.sh")


def test_smoke_accepts_a_dangling_symlink(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """An installed symlink exists even while its target is absent."""
    project = render(tmp_path, copier)
    link = tmp_path / "installed" / "widget-link"
    link.parent.mkdir()
    link.symlink_to("missing-target")
    result = _run_smoke_test(
        project.path, tmp_path, (("widget-link", "normal", ""),), ()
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
        ("payload",),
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
    print("3.2.1-1")
"""
    )
    dnf = bin_dir / "dnf"
    dnf.write_text(
        """#!/bin/bash
set -eu
if [[ $* == *repoquery* ]]; then
    if [[ $INSTALLED_ARCH == noarch ]]; then
        # The repository supplies x86_64 candidates even for noarch installs.
        [[ $* != *--archlist=* ]]
    else
        [[ $* == *--archlist=x86_64,noarch* ]]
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
        "CANDIDATES": str(candidates),
        "COMPARISONS": str(comparisons),
    }
    scenarios = (
        ("", 0, 0, 0, "no distribution candidate"),
        ("3.0-1\n", 0, 0, 2, "UPGRADE OK"),
        ("3.2.1-1\n", 0, 1, 2, "does not sort below"),
        ("4.0-1\n", 0, 1, 2, "does not sort below"),
        ("3.0-1\n2.9-1\n", 0, 0, 4, "UPGRADE OK"),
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

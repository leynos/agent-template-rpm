"""Properties of the generated build script that must not regress.

These are the invariants the source project earned the hard way: a URL that
may carry a token never reaches the log, failures are never masked, and the
package identity is threaded consistently through the scripts that assert on
it.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from pytest_copier.plugin import CopierFixture

from tests.helpers import read, render


def test_the_tarball_url_is_never_logged(tmp_path: Path, copier: CopierFixture) -> None:
    """No diagnostic interpolates the URL, which may carry userinfo or a token."""
    project = render(tmp_path, copier)
    script = read(project, "scripts/build-rpm.sh")
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "tarball_url" not in stripped:
            continue
        # The only permitted uses are the assignment itself and passing it to
        # curl; neither is a log statement.
        assert not stripped.startswith("log_event"), line
        assert not stripped.startswith("echo"), line


def test_the_build_refuses_to_run_without_a_checksum(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """An unset checksum stops the build rather than fetching unverified bytes."""
    project = render(tmp_path, copier)
    script = read(project, "scripts/build-rpm.sh")
    assert "no upstream checksum is set" in script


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
    for relative_path in (
        "scripts/build-rpm.sh",
        "scripts/tests/test-build-rpm.sh",
        "scripts/tests/model_check.py",
    ):
        assert "widget-tools-3.2.1.tar.gz" in read(project, relative_path) or (
            "tar.gz" in read(project, relative_path)
        ), relative_path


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


def test_publication_uses_a_scoped_move_seam(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """PUBLISH_MV covers the two publication moves and nothing else."""
    project = render(tmp_path, copier)
    script = read(project, "scripts/build-rpm.sh")
    uses = re.findall(r'"\$\{PUBLISH_MV\}"', script)
    assert len(uses) == 2, f"expected two publication moves, found {len(uses)}"


def test_the_secret_redaction_case_is_generated(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """The generated suite keeps a case proving the URL stays out of the log."""
    project = render(tmp_path, copier)
    suite = read(project, "scripts/tests/test-build-rpm.sh")
    assert "s3cr3tpassw0rd" in suite
    assert "hunter2token" in suite


def test_smoke_uses_rpm_file_states(tmp_path: Path, copier: CopierFixture) -> None:
    """Only files rpm actually installed are required to exist.

    The container images set ``tsflags=nodocs`` and honour ``install_langs``,
    so a smoke test requiring every path in ``rpm -ql`` to exist would fail
    on any package shipping a man page. rpm records a per-file state at
    install time; that is the oracle, not a guess at the image's policy.
    """
    project = render(tmp_path, copier)
    smoke = read(project, "tests/smoke/test.sh")
    assert "FILESTATES" in smoke
    assert '[ "$state" = normal ] || continue' in smoke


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

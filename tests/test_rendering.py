"""Rendered package metadata and repository layout follow the questionnaire.

The pytest-copier and temporary-directory fixtures render isolated projects
through ``tests.helpers.render``. File helpers check package names, epoch,
architecture and build-system choices. A separate parent-documentation check
requires a dedicated guide heading for every public Copier question.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from pytest_copier.plugin import CopierFixture

from tests.helpers import exists, read, render

EXPECTED_FILES = [
    "README.md",
    "AGENTS.md",
    "Makefile",
    ".gitignore",
    ".fmf/version",
    "docs/users-guide.md",
    "docs/developers-guide.md",
    "scripts/build-rpm.sh",
    "scripts/lib/fetch.bash",
    "scripts/lib/container.bash",
    "scripts/lib/diagnostics.bash",
    "scripts/lib/publish.bash",
    "scripts/clean.sh",
    "scripts/tests/test-build-rpm.sh",
    "scripts/tests/model_check.py",
    "tests/smoke/main.fmf",
    "tests/smoke/test.sh",
    "tests/upgrade/main.fmf",
    "tests/upgrade/test.sh",
    "tests/rpmlint/main.fmf",
    "tests/rpmlint/test.sh",
    ".github/workflows/ci.yml",
    ".github/workflows/release.yml",
]


@pytest.mark.parametrize("relative_path", EXPECTED_FILES)
def test_expected_file_is_generated(
    tmp_path: Path, copier: CopierFixture, relative_path: str
) -> None:
    """Every file the generated project needs is rendered."""
    project = render(tmp_path, copier)
    assert exists(project, relative_path), f"{relative_path} was not generated"


def test_spec_is_named_after_the_package(tmp_path: Path, copier: CopierFixture) -> None:
    """The spec file takes the package name, as rpmbuild conventions expect."""
    project = render(tmp_path, copier)
    assert exists(project, "widget-tools.spec"), (
        "The spec file takes the package name, as rpmbuild conventions expect."
    )


def test_spec_carries_the_answers(tmp_path: Path, copier: CopierFixture) -> None:
    """Spec metadata comes from the questionnaire, not from placeholders."""
    project = render(tmp_path, copier)
    spec = read(project, "widget-tools.spec")
    assert "Name:           widget-tools" in spec, (
        "Spec metadata comes from the questionnaire, not from placeholders."
    )
    assert "Version:        3.2.1" in spec, (
        "Spec metadata comes from the questionnaire, not from placeholders."
    )
    assert "Summary:        Tools for widget wrangling" in spec, (
        "Spec metadata comes from the questionnaire, not from placeholders."
    )
    assert "License:        MIT" in spec, (
        "Spec metadata comes from the questionnaire, not from placeholders."
    )
    assert "URL:            https://github.com/example/widget-tools" in spec, (
        "Spec metadata comes from the questionnaire, not from placeholders."
    )


def test_scripts_are_executable(tmp_path: Path, copier: CopierFixture) -> None:
    """The generated scripts keep their executable bit through rendering."""
    project = render(tmp_path, copier)
    for relative_path in (
        "scripts/build-rpm.sh",
        "scripts/clean.sh",
        "scripts/tests/test-build-rpm.sh",
        "scripts/tests/model_check.py",
    ):
        path = Path(project.path) / relative_path
        assert path.stat().st_mode & 0o111, f"{relative_path} is not executable"


class TestEpoch:
    """Epoch appears only when it would change the upgrade ordering."""

    def test_zero_epoch_is_omitted(self, tmp_path: Path, copier: CopierFixture) -> None:
        """A zero epoch must not emit an Epoch: tag."""
        project = render(tmp_path, copier, package_epoch=0)
        assert "Epoch:" not in read(project, "widget-tools.spec"), (
            "A zero epoch must not emit an Epoch: tag."
        )

    def test_nonzero_epoch_is_emitted(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """A non-zero epoch reaches both the tag and the changelog entry."""
        project = render(tmp_path, copier, package_epoch=2)
        spec = read(project, "widget-tools.spec")
        assert "Epoch:          2" in spec, (
            "A non-zero epoch reaches both the tag and the changelog entry."
        )
        assert "- 2:3.2.1-1" in spec, (
            "A non-zero epoch reaches both the tag and the changelog entry."
        )

    def test_epoch_reaches_the_installed_version_checks(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """The smoke and upgrade tests compare against the epoch-qualified EVR."""
        project = render(tmp_path, copier, package_epoch=2)
        for relative_path in ("tests/smoke/test.sh", "tests/upgrade/test.sh"):
            assert "expected_evr='2:3.2.1'" in read(project, relative_path), (
                "The smoke and upgrade tests compare against the epoch-qualified EVR."
            )


class TestBuildSystem:
    """Each build system selects its own %build and %install boilerplate."""

    @pytest.mark.parametrize(
        ("build_system", "expected"),
        [
            ("autotools", ("%configure", "%make_build", "%make_install")),
            ("cmake", ("%cmake", "%cmake_build", "%cmake_install")),
            ("meson", ("%meson", "%meson_build", "%meson_install")),
        ],
    )
    def test_boilerplate_matches_the_build_system(
        self,
        tmp_path: Path,
        copier: CopierFixture,
        build_system: str,
        expected: tuple[str, ...],
    ) -> None:
        """The selected build system's macros appear in the spec."""
        project = render(tmp_path, copier, build_system=build_system)
        spec = read(project, "widget-tools.spec")
        for macro in expected:
            assert macro in spec, (
                "The selected build system's macros appear in the spec."
            )

    def test_custom_leaves_a_marked_gap(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """A custom build system leaves TODOs rather than a wrong default."""
        project = render(tmp_path, copier, build_system="custom")
        spec = read(project, "widget-tools.spec")
        assert "TODO: replace with the upstream build invocation." in spec, (
            "A custom build system leaves TODOs rather than a wrong default."
        )


class TestArchitecture:
    """BuildArch follows the noarch answer."""

    def test_noarch_is_declared(self, tmp_path: Path, copier: CopierFixture) -> None:
        """A noarch package declares BuildArch."""
        project = render(tmp_path, copier, is_noarch=True)
        assert "BuildArch:      noarch" in read(project, "widget-tools.spec"), (
            "A noarch package declares BuildArch."
        )

    def test_arch_package_omits_buildarch(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """An architecture-specific package leaves BuildArch unset."""
        project = render(tmp_path, copier, is_noarch=False)
        assert "BuildArch:" not in read(project, "widget-tools.spec"), (
            "An architecture-specific package leaves BuildArch unset."
        )

    @pytest.mark.parametrize(("noarch", "arch"), [(True, "noarch"), (False, "x86_64")])
    def test_noarch_reaches_the_test_fixtures(
        self, tmp_path: Path, copier: CopierFixture, noarch: bool, arch: str
    ) -> None:
        """The host-side stubs name fixture RPMs for the right architecture."""
        project = render(tmp_path, copier, is_noarch=noarch)
        suite = read(project, "scripts/tests/test-build-rpm.sh")
        assert f"widget-tools-3.2.1-1.stub.{arch}.rpm" in suite, (
            "The host-side stubs name fixture RPMs for the right architecture."
        )


def test_packager_guide_covers_questionnaire() -> None:
    """Each public Copier question has a dedicated heading in the packager guide."""
    root = Path(__file__).resolve().parents[1]
    config = yaml.safe_load((root / "copier.yaml").read_text(encoding="utf-8"))
    guide = (root / "docs/users-guide.md").read_text(encoding="utf-8")
    questions = {key for key in config if not key.startswith("_")}
    assert questions, "Copier must expose at least one public questionnaire entry"
    headings = set(re.findall(r"^### `([^`]+)`$", guide, re.MULTILINE))
    assert questions <= headings, (
        f"questions lack dedicated guide headings: {sorted(questions - headings)}"
    )

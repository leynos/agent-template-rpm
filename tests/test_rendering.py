"""The rendered project has the files and spec metadata it should."""

from __future__ import annotations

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
    assert exists(project, "widget-tools.spec")


def test_spec_carries_the_answers(tmp_path: Path, copier: CopierFixture) -> None:
    """Spec metadata comes from the questionnaire, not from placeholders."""
    project = render(tmp_path, copier)
    spec = read(project, "widget-tools.spec")
    assert "Name:           widget-tools" in spec
    assert "Version:        3.2.1" in spec
    assert "Summary:        Tools for widget wrangling" in spec
    assert "License:        MIT" in spec
    assert "URL:            https://github.com/example/widget-tools" in spec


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


@pytest.mark.parametrize("build_system", ("autotools", "cmake", "meson", "custom"))
def test_comments_and_deferred_work_policy(
    tmp_path: Path, copier: CopierFixture, build_system: str
) -> None:
    """Every generated variant retains the policy and has no spec action markers."""
    project = render(tmp_path, copier, build_system=build_system)
    agents = read(project, "AGENTS.md")
    normalized = " ".join(agents.split())
    required = (
        "## Comments and deferred work",
        "Refactor avoidable complexity rather than documenting it.",
        "Do not narrate the implementation or rationalize remediable deficiencies.",
        "prefer a proportionate enforcement mechanism.",
        (
            "Every actionable `TODO`, `FIXME`, `HACK`, `XXX`, or equivalent marker "
            "must reference an open issue in the repository's issue tracker."
        ),
        "An external issue reference does not replace a local tracking issue.",
        (
            "Required diagnostic suppressions must carry a specific justification, "
            "not a spurious `TODO` or `FIXME`."
        ),
        "Temporary suppressions must reference a local issue tracking their removal.",
        (
            "Remove obsolete markers and retire resolved workarounds when the "
            "supported dependency and toolchain ranges permit."
        ),
        "Reconcile closed or superseded local issues against the implementation.",
        "Do not expand an unrelated change merely to eliminate comments.",
        "Confirm that they comply with the comments and deferred-work policy.",
        (
            "Temporary diagnostic exceptions and upstream workarounds require open "
            "local issues;"
        ),
    )
    for clause in required:
        assert clause in normalized, f"missing rendered policy clause: {clause}"
    spec = read(project, "widget-tools.spec")
    for marker in ("TODO", "FIXME", "HACK", "XXX"):
        assert marker not in spec, f"unexpected untracked spec marker: {marker}"
    guide = read(project, "docs/developers-guide.md")
    assert "## Initial packaging checklist" in guide
    assert "## Comments, deferred work and diagnostic exceptions" in guide


class TestEpoch:
    """Epoch appears only when it would change the upgrade ordering."""

    def test_zero_epoch_is_omitted(self, tmp_path: Path, copier: CopierFixture) -> None:
        """A zero epoch must not emit an Epoch: tag."""
        project = render(tmp_path, copier, package_epoch=0)
        assert "Epoch:" not in read(project, "widget-tools.spec")

    def test_nonzero_epoch_is_emitted(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """A non-zero epoch reaches both the tag and the changelog entry."""
        project = render(tmp_path, copier, package_epoch=2)
        spec = read(project, "widget-tools.spec")
        assert "Epoch:          2" in spec
        assert "- 2:3.2.1-1" in spec

    def test_epoch_reaches_the_installed_version_checks(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """The smoke and upgrade tests compare against the epoch-qualified EVR."""
        project = render(tmp_path, copier, package_epoch=2)
        for relative_path in ("tests/smoke/test.sh", "tests/upgrade/test.sh"):
            assert "expected_evr='2:3.2.1'" in read(project, relative_path)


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
            assert macro in spec

    def test_custom_documents_initial_setup(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """Custom builds identify setup without inventing a downstream issue."""
        project = render(tmp_path, copier, build_system="custom")
        spec = read(project, "widget-tools.spec")
        assert "Custom-build setup: upstream build invocation placeholder." in spec
        assert "Custom-build setup: upstream install invocation placeholder." in spec
        assert "Custom-build setup: package-specific BuildRequires belong here." in spec


class TestArchitecture:
    """BuildArch follows the noarch answer."""

    def test_noarch_is_declared(self, tmp_path: Path, copier: CopierFixture) -> None:
        """A noarch package declares BuildArch."""
        project = render(tmp_path, copier, is_noarch=True)
        assert "BuildArch:      noarch" in read(project, "widget-tools.spec")

    def test_arch_package_omits_buildarch(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """An architecture-specific package leaves BuildArch unset."""
        project = render(tmp_path, copier, is_noarch=False)
        assert "BuildArch:" not in read(project, "widget-tools.spec")

    def test_noarch_reaches_the_test_fixtures(
        self, tmp_path: Path, copier: CopierFixture
    ) -> None:
        """The host-side stubs name fixture RPMs for the right architecture."""
        project = render(tmp_path, copier, is_noarch=True)
        suite = read(project, "scripts/tests/test-build-rpm.sh")
        assert "widget-tools-3.2.1-1.stub.noarch.rpm" in suite


def test_packager_guide_covers_questionnaire() -> None:
    """Each public Copier question has a named entry in the packager guide."""
    root = Path(__file__).resolve().parents[1]
    config = yaml.safe_load((root / "copier.yaml").read_text(encoding="utf-8"))
    guide = (root / "docs/users-guide.md").read_text(encoding="utf-8")
    questions = {key for key in config if not key.startswith("_")}
    assert questions
    assert {key for key in questions if f"`{key}`" not in guide} == set()

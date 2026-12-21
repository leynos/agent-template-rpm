"""Target selection reaches the plans, the Makefile and the workflows.

A target that is switched off must leave nothing behind: no plan, no make
target, and no CI matrix entry. A stray reference would fail only later, in
a container, for a reason that looks nothing like the cause.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pytest_copier.plugin import CopierFixture

from tests.helpers import exists, read, render

FEDORA_PLAN = "plans/fedora-43.fmf"
ROCKY_PLAN = "plans/rocky-10.fmf"


def test_both_targets_generate_both_plans(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Enabling both distributions generates a plan for each.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier)
    assert exists(project, FEDORA_PLAN), (
        "Enabling both distributions generates a plan for each."
    )
    assert exists(project, ROCKY_PLAN), (
        "Enabling both distributions generates a plan for each."
    )


@pytest.mark.parametrize(
    ("answers", "expected_plan"),
    [
        ({"target_rocky": False}, FEDORA_PLAN),
        ({"target_fedora": False}, ROCKY_PLAN),
    ],
)
def test_disabled_target_generates_no_plan(
    tmp_path: Path,
    copier: CopierFixture,
    answers: dict[str, bool],
    expected_plan: str,
) -> None:
    """A disabled distribution leaves no plan behind.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    answers : dict[str, bool]
        Distribution switches for this parameterized case.
    expected_plan : str
        Plan path belonging to the enabled distribution.
    """
    project = render(tmp_path, copier, **answers)
    root = Path(project.path)
    assert set(root.glob("plans/*.fmf")) == {root / expected_plan}, (
        "A disabled distribution leaves no plan behind."
    )


def test_makefile_has_a_target_pair_per_distribution(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Each enabled distribution gets an rpm- and a test- target.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier)
    makefile = read(project, "Makefile")
    for target in ("rpm-fedora-43", "test-fedora-43", "rpm-rocky-10", "test-rocky-10"):
        assert f"{target}:" in makefile, (
            "Each enabled distribution gets an rpm- and a test- target."
        )


def test_disabled_target_leaves_no_make_target(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Switching a distribution off removes its make targets entirely.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier, target_rocky=False)
    makefile = read(project, "Makefile")
    assert "rocky" not in makefile, (
        "Switching a distribution off removes its make targets entirely."
    )
    assert "ROCKY_IMAGE" not in makefile, (
        "Switching a distribution off removes its make targets entirely."
    )


def test_test_targets_depend_on_the_host_side_suite(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Each test target depends on unit, so CI runs it on a single target run.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier)
    makefile = read(project, "Makefile")
    assert "test-fedora-43: unit rpm-fedora-43" in makefile, (
        "Each test target depends on unit, so CI runs it on a single target run."
    )
    assert "test-rocky-10: unit rpm-rocky-10" in makefile, (
        "Each test target depends on unit, so CI runs it on a single target run."
    )


def test_ci_matrix_lists_the_enabled_targets(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """The CI matrix matches the selected distributions.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier)
    assert "target: [fedora-43, rocky-10]" in read(
        project, ".github/workflows/ci.yml"
    ), "The CI matrix matches the selected distributions."

    single = render(tmp_path / "single", copier, target_fedora=False)
    assert "target: [rocky-10]" in read(single, ".github/workflows/ci.yml"), (
        "The CI matrix matches the selected distributions."
    )


def test_workflow_expressions_survive_rendering(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """GitHub's ${{ }} expressions are not eaten by Jinja.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier)
    ci = read(project, ".github/workflows/ci.yml")
    assert "${{ matrix.target }}" in ci, (
        "GitHub's ${{ }} expressions are not eaten by Jinja."
    )
    assert "${{ github.workflow }}-${{ github.ref }}" in ci, (
        "GitHub's ${{ }} expressions are not eaten by Jinja."
    )
    release = read(project, ".github/workflows/release.yml")
    assert "${{ github.token }}" in release, (
        "GitHub's ${{ }} expressions are not eaten by Jinja."
    )


def test_rpmlint_is_disabled_on_rocky(tmp_path: Path, copier: CopierFixture) -> None:
    """rpmlint is absent from Rocky's base repositories, so the test adjusts off.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier)
    metadata = read(project, "tests/rpmlint/main.fmf")
    assert "enabled: false" in metadata, (
        "rpmlint is absent from Rocky's base repositories, so the test adjusts off."
    )
    assert "distro == rocky-10" in metadata, (
        "rpmlint is absent from Rocky's base repositories, so the test adjusts off."
    )


def test_rpmlint_has_no_adjust_without_rocky(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """With Rocky switched off there is nothing to adjust away.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory receiving rendered projects.
    copier : CopierFixture
        Fixture rendering the template with selected answers.
    """
    project = render(tmp_path, copier, target_rocky=False)
    assert "adjust:" not in read(project, "tests/rpmlint/main.fmf"), (
        "With Rocky switched off there is nothing to adjust away."
    )

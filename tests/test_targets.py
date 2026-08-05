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
    """Enabling both distributions generates a plan for each."""
    project = render(tmp_path, copier)
    assert exists(project, FEDORA_PLAN)
    assert exists(project, ROCKY_PLAN)


@pytest.mark.parametrize(
    ("answers", "present", "absent"),
    [
        ({"target_rocky": False}, FEDORA_PLAN, ROCKY_PLAN),
        ({"target_fedora": False}, ROCKY_PLAN, FEDORA_PLAN),
    ],
)
def test_disabled_target_generates_no_plan(
    tmp_path: Path,
    copier: CopierFixture,
    answers: dict[str, bool],
    present: str,
    absent: str,
) -> None:
    """A disabled distribution leaves no plan behind."""
    project = render(tmp_path, copier, **answers)
    assert exists(project, present)
    assert not exists(project, absent)


def test_makefile_has_a_target_pair_per_distribution(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Each enabled distribution gets an rpm- and a test- target."""
    project = render(tmp_path, copier)
    makefile = read(project, "Makefile")
    for target in ("rpm-fedora-43", "test-fedora-43", "rpm-rocky-10", "test-rocky-10"):
        assert f"{target}:" in makefile


def test_disabled_target_leaves_no_make_target(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Switching a distribution off removes its make targets entirely."""
    project = render(tmp_path, copier, target_rocky=False)
    makefile = read(project, "Makefile")
    assert "rocky" not in makefile
    assert "ROCKY_IMAGE" not in makefile


def test_test_targets_depend_on_the_host_side_suite(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """Each test target depends on unit, so CI runs it on a single target run."""
    project = render(tmp_path, copier)
    makefile = read(project, "Makefile")
    assert "test-fedora-43: unit rpm-fedora-43" in makefile
    assert "test-rocky-10: unit rpm-rocky-10" in makefile


def test_ci_matrix_lists_the_enabled_targets(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """The CI matrix matches the selected distributions."""
    project = render(tmp_path, copier)
    assert "target: [fedora-43, rocky-10]" in read(project, ".github/workflows/ci.yml")

    single = render(tmp_path / "single", copier, target_fedora=False)
    assert "target: [rocky-10]" in read(single, ".github/workflows/ci.yml")


def test_workflow_expressions_survive_rendering(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """GitHub's ${{ }} expressions are not eaten by Jinja."""
    project = render(tmp_path, copier)
    ci = read(project, ".github/workflows/ci.yml")
    assert "${{ matrix.target }}" in ci
    assert "${{ github.workflow }}-${{ github.ref }}" in ci
    release = read(project, ".github/workflows/release.yml")
    assert "${{ github.token }}" in release


def test_rpmlint_is_disabled_on_rocky(tmp_path: Path, copier: CopierFixture) -> None:
    """rpmlint is absent from Rocky's base repositories, so the test adjusts off."""
    project = render(tmp_path, copier)
    metadata = read(project, "tests/rpmlint/main.fmf")
    assert "enabled: false" in metadata
    assert "distro == rocky-10" in metadata


def test_rpmlint_has_no_adjust_without_rocky(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """With Rocky switched off there is nothing to adjust away."""
    project = render(tmp_path, copier, target_rocky=False)
    assert "adjust:" not in read(project, "tests/rpmlint/main.fmf")

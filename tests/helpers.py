"""Shared inputs and file helpers for the parent template tests.

Test modules import ``render`` to combine ``DEFAULT_ANSWERS`` with each case's
answers through the pytest-copier fixture. ``read`` and ``exists`` inspect the
rendered project, while ``tool_available`` selects installed external gates.
The fixed defaults keep package identity and changelog dates reproducible.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from pytest_copier.plugin import CopierFixture, CopierProject

DEFAULT_ANSWERS: dict[str, Any] = {
    "project_name": "Widget Tools",
    "package_name": "widget-tools",
    "package_summary": "Tools for widget wrangling",
    "package_description": "A package built from an upstream release tarball.",
    "upstream_version": "3.2.1",
    "upstream_url": "https://github.com/example/widget-tools",
    "source_url": (
        "https://github.com/example/widget-tools/releases/download/"
        "3.2.1/widget-tools-3.2.1.tar.xz"
    ),
    "source_archive_extension": "tar.xz",
    "source_sha256": "0" * 64,
    "build_system": "autotools",
    "is_noarch": False,
    "package_epoch": 0,
    "license_id": "MIT",
    "target_fedora": True,
    "fedora_release": "43",
    "fedora_image": "registry.fedoraproject.org/fedora:43",
    "target_rocky": True,
    "rocky_release": "10",
    "rocky_image": "quay.io/rockylinux/rockylinux:10",
    "maintainer_name": "Example Maintainer",
    "maintainer_email": "maintainer@example.com",
    "changelog_date": "Mon Jan 05 2026",
}


def render(tmp_path: Path, copier: CopierFixture, **overrides: Any) -> CopierProject:
    """Render a generated packaging repository with the given answers."""
    answers = DEFAULT_ANSWERS | overrides
    return copier.copy(tmp_path, **answers)


def read(project: CopierProject, relative_path: str) -> str:
    """Return the text of a generated file."""
    return (Path(project.path) / relative_path).read_text(encoding="utf-8")


def exists(project: CopierProject, relative_path: str) -> bool:
    """Return whether a generated path exists."""
    return (Path(project.path) / relative_path).exists()


def tool_available(name: str) -> bool:
    """Return whether an external tool needed by a gate is installed."""
    return shutil.which(name) is not None

"""Pytest fixtures configuring pytest-copier's template selection.

pytest-copier builds a temporary Git repository from the paths listed by
``copier_template_paths`` before rendering. Narrowing it to the real Copier
inputs keeps the parent repository's own tests and caches out of the
rendered projects.
"""

from __future__ import annotations

import pytest


@pytest.fixture(scope="session")
def copier_template_paths() -> list[str]:
    """Copy only template inputs into pytest-copier's temporary Git repo."""
    return ["copier.yaml", "template"]

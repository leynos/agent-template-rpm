"""The generated model retains lock ownership and reaps cancellation probes.

These tests load scripts/tests/model_check.py rendered from
template/scripts/tests/model_check.py.jinja to exercise lock ownership,
cancellation cleanup and fault reporting independently of the shell suite.
"""

from __future__ import annotations

import runpy
import signal
import subprocess
from pathlib import Path
from typing import Protocol
from unittest.mock import Mock

import pytest
from pytest_copier.plugin import CopierFixture

from tests.helpers import render


class PublicationState(Protocol):
    """Publication state observed by the lock ownership regression."""

    publish_owner: str | None
    in_critical: int


def test_failed_validation_preserves_other_owner(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """An abort before publication cannot release another build's lock."""
    project = render(tmp_path, copier)
    model = runpy.run_path(str(Path(project.path) / "scripts/tests/model_check.py"))
    first = model["build_steps"]("A", {"build": "success", "publish": "fallback"})
    second = model["build_steps"]("B", {"build": "partial", "publish": "first"})
    label, publish = first[5]

    def observe_owner(state: PublicationState) -> None:
        assert state.publish_owner == "A", "B released A's lock"
        assert state.in_critical == 1, "B changed A's critical count"
        publish(state)

    first[5] = label, observe_owner
    violations = model["run_schedule"]({"A": first, "B": second}, ["A"] * 5 + ["B"] * 4)
    assert violations == [], f"Lock ownership failed: {violations}"


@pytest.mark.parametrize("timeout", ["start", "communicate", "none"])
def test_cancellation_always_reaps_process_group(
    tmp_path: Path, copier: CopierFixture, monkeypatch: pytest.MonkeyPatch, timeout: str
) -> None:
    """Both timeout paths and normal cancellation kill descendants and reap."""
    project = render(tmp_path, copier)
    model = runpy.run_path(str(Path(project.path) / "scripts/tests/model_check.py"))
    sandbox = Mock(root=tmp_path)
    sandbox.base_env.return_value = {}
    process = Mock(pid=987654, args=["probe"], returncode=-signal.SIGTERM)
    process.communicate.side_effect = (
        [subprocess.TimeoutExpired("probe", 60), ("", "")]
        if timeout == "communicate"
        else [("output", "error"), ("", "")]
    )
    monkeypatch.setattr(subprocess, "Popen", Mock(return_value=process))
    kill_group = Mock()
    monkeypatch.setattr(model["os"], "killpg", kill_group)
    monkeypatch.setattr(
        model["select"],
        "select",
        lambda *args: ([], [], []) if timeout == "start" else ([1], [], []),
    )
    if timeout == "none":
        result = model["run_cancelled_build"](sandbox, {})
        assert result.returncode == -signal.SIGTERM, (
            "Normal cancellation lost its status"
        )
        assert result.stdout == "output", "Normal cancellation lost its output"
    else:
        error = (
            model["CheckFailure"] if timeout == "start" else subprocess.TimeoutExpired
        )
        with pytest.raises(error):
            model["run_cancelled_build"](sandbox, {})
    assert kill_group.call_args.args == (process.pid, signal.SIGKILL), (
        "Descendants survived"
    )
    process.communicate.assert_called_with()


def test_model_reports_seeded_lock_violation(
    tmp_path: Path, copier: CopierFixture
) -> None:
    """A corrupted publication count fails the checker and reports its seed."""
    project = render(tmp_path, copier)
    probe = """import runpy
import sys

model = runpy.run_path("scripts/tests/model_check.py")
namespace = model["main"].__globals__
original_steps = namespace["build_steps"]


def corrupt_steps(name, scenario):
    steps = original_steps(name, scenario)
    label, acquire = steps[4]

    def acquire_twice(state):
        acquire(state)
        state.in_critical += 1

    steps[4] = label, acquire_twice
    return steps


namespace["build_steps"] = corrupt_steps
namespace["executed_cases"] = lambda rng, limit: []
sys.argv = ["model_check.py", "--seed", "417", "--schedules", "1"]
sys.exit(model["main"]())
"""
    result = subprocess.run(
        ["python3", "-c", probe],
        cwd=project.path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, "The model accepted a corrupted lock count"
    assert "seed=417" in result.stderr, "The failing schedule omitted its seed"
    assert "two builds inside the publication critical section" in result.stderr, (
        "The checker failed without detecting the injected invariant violation"
    )
    assert "MODEL CHECK OK" not in result.stdout, "The model reported false success"

#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Generate ``typos.toml`` from the shared en-GB-oxendict dictionary.

The shared dictionary is refreshed into an untracked repository-local cache
only when the authoritative copy is newer. A valid same-source cache remains usable when
the network is unavailable, and ``typos.local.toml`` supplies the narrow
repository-specific policy that must not weaken the estate-wide base.
"""

import dataclasses
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import typos_rollout as rollout

DEFAULT_BASE_URL = (
    "https://raw.githubusercontent.com/leynos/agent-helper-scripts/"
    "refs/heads/main/data/typos-oxendict-base.toml"
)
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent


def dictionary_from_cache(repository: Path = REPOSITORY_ROOT) -> rollout.Dictionary:
    """Load the cached shared base merged with repository policy.

    Parameters
    ----------
    repository : Path
        Repository containing the cache and optional local overlay.

    Returns
    -------
    rollout.Dictionary
        Validated, merged dictionary.

    Raises
    ------
    OSError
        A required input cannot be read.
    ValueError, TypeError
        A dictionary is invalid or corrections conflict.
    """
    dictionary = rollout.load_dictionary(repository / ".typos-oxendict-base.toml")
    local_overlay = repository / "typos.local.toml"
    if local_overlay.exists():
        dictionary = rollout.merge_dictionaries(
            dictionary,
            rollout.load_dictionary(local_overlay),
        )
    return dictionary


def render_config(dictionary: rollout.Dictionary) -> str:
    """Render configuration from a validated dictionary without filesystem access.

    Parameters
    ----------
    dictionary : rollout.Dictionary
        Validated dictionary including local policy.

    Returns
    -------
    str
        Deterministic TOML configuration without writing files.

    Raises
    ------
    ValueError
        Generated corrections conflict or the resulting TOML is invalid.
    """
    return rollout.render_typos_config(dictionary)


@dataclasses.dataclass(frozen=True)
class GenerationResult:
    """The refresh outcome and the configuration destination written by main.

    Attributes
    ----------
    refresh : RefreshResult
        Validated dictionary and refresh outcome.
    output : Path
        Destination of the generated spelling configuration.
    """

    refresh: rollout.RefreshResult
    output: Path


def main(
    output: Path | None = None,
    *,
    repository: Path = REPOSITORY_ROOT,
    source: str | Path | rollout.HttpSource = DEFAULT_BASE_URL,
    offline: bool = False,
) -> GenerationResult:
    """Refresh the shared base cache and write merged configuration.

    Parameters
    ----------
    output : Path or None
        Destination, defaulting to typos.toml in the repository.
    repository : Path
        Repository containing cache, metadata and local overlay.
    source : str, Path or rollout.HttpSource
        HTTPS URL, local source path, or URL with an injected transport.
    offline : bool
        Require a usable cache without contacting the source.

    Returns
    -------
    GenerationResult
        Refresh status, dictionary contents and written configuration path.

    Raises
    ------
    OSError
        Reading or writing fails, or no usable cache can cover a transport error.
    ValueError, TypeError
        The source scheme or dictionary contents are invalid.
    """
    result = rollout.refresh_base(
        source,
        repository / ".typos-oxendict-base.toml",
        metadata=repository / ".typos-oxendict-base.json",
        offline=offline,
    )
    destination = output if output is not None else repository / "typos.toml"
    dictionary = result.dictionary
    overlay = repository / "typos.local.toml"
    if overlay.exists():
        dictionary = rollout.merge_dictionaries(
            dictionary, rollout.load_dictionary(overlay)
        )
    rollout.write_config(destination, dictionary)
    return GenerationResult(result, destination)


if __name__ == "__main__":
    refresh = main()
    print(f"{refresh.refresh.status}: {refresh.output}")

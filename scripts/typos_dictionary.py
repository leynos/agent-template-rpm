"""Merge spelling dictionaries and expand Oxford spelling rules.

Dictionary represents accepted words, corrections and exclusions in memory.
The codec uses these rules when translating shared dictionaries for consumers.
"""

from __future__ import annotations

import dataclasses

SUFFIX_PAIRS = (
    ("ise", "ize"),
    ("ises", "izes"),
    ("ised", "ized"),
    ("ising", "izing"),
    ("iser", "izer"),
    ("isers", "izers"),
    ("isable", "izable"),
    ("isation", "ization"),
    ("isations", "izations"),
)


@dataclasses.dataclass(frozen=True)
class Dictionary:
    """Curated words, corrections and exclusions for spelling checks.

    Attributes
    ----------
    stems : tuple[str, ...]
        Roots expanded with Oxford suffixes.
    accepted : tuple[str, ...]
        Words to retain unchanged.
    corrections : tuple[tuple[str, str], ...]
        Explicit source and replacement pairs.
    ignore_patterns : tuple[str, ...]
        Text patterns excluded from spelling checks.
    excluded_files : tuple[str, ...]
        Paths excluded from spelling checks.
    """

    stems: tuple[str, ...] = ()
    accepted: tuple[str, ...] = ()
    corrections: tuple[tuple[str, str], ...] = ()
    ignore_patterns: tuple[str, ...] = ()
    excluded_files: tuple[str, ...] = ()


def merge_dictionaries(base: Dictionary, local: Dictionary) -> Dictionary:
    """Merge shared and local dictionary entries.

    Parameters
    ----------
    base : Dictionary
        Shared dictionary policy.
    local : Dictionary
        Repository overlay.

    Returns
    -------
    Dictionary
        Sorted union of entries.

    Raises
    ------
    ValueError
        The overlay assigns a conflicting correction.
    """
    corrections = dict(base.corrections)
    for word, correction in local.corrections:
        existing = corrections.get(word)
        if existing is not None and existing != correction:
            message = (
                f"conflicting correction for {word!r}: {existing!r} != {correction!r}"
            )
            raise ValueError(message)
        corrections[word] = correction
    return Dictionary(
        stems=tuple(sorted(set(base.stems) | set(local.stems))),
        accepted=tuple(sorted(set(base.accepted) | set(local.accepted))),
        corrections=tuple(sorted(corrections.items())),
        ignore_patterns=tuple(
            sorted(set(base.ignore_patterns) | set(local.ignore_patterns))
        ),
        excluded_files=tuple(
            sorted(set(base.excluded_files) | set(local.excluded_files))
        ),
    )


def generate_word_mappings(dictionary: Dictionary) -> dict[str, str]:
    """Expand stems and explicit words into deterministic mappings.

    Parameters
    ----------
    dictionary : Dictionary
        Stems, accepted words and explicit corrections.

    Returns
    -------
    dict[str, str]
        Sorted mappings for the spelling checker.

    Raises
    ------
    ValueError
        Generated and explicit corrections conflict.
    """
    mappings = {word: word for word in dictionary.accepted}

    def add(word: str, correction: str) -> None:
        """Reject contradictory corrections for the same spelling."""
        existing = mappings.get(word)
        if existing is not None and existing != correction:
            message = (
                f"conflicting generated correction for {word!r}: "
                f"{existing!r} != {correction!r}"
            )
            raise ValueError(message)
        mappings[word] = correction

    for word, correction in dictionary.corrections:
        add(word, correction)
    for stem in dictionary.stems:
        for plain_british, oxford in SUFFIX_PAIRS:
            add(f"{stem}{plain_british}", f"{stem}{oxford}")
            add(f"{stem}{oxford}", f"{stem}{oxford}")
    return dict(sorted(mappings.items()))

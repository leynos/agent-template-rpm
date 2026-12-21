"""Parse, merge and render the shared Oxford spelling dictionary.

This pure domain module defines Dictionary, validates TOML text and expands
Oxford mappings. Storage and refresh consume these rules without adding I/O.
"""

from __future__ import annotations

import collections.abc as cabc
import dataclasses
import json
import tomllib

SCHEMA_VERSION = 1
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
    """Curated words and exclusions used to generate a ``typos`` config."""

    stems: tuple[str, ...] = ()
    accepted: tuple[str, ...] = ()
    corrections: tuple[tuple[str, str], ...] = ()
    ignore_patterns: tuple[str, ...] = ()
    excluded_files: tuple[str, ...] = ()


def _string_list(table: cabc.Mapping[str, object], key: str) -> tuple[str, ...]:
    """Read and validate a list of strings from a TOML table."""
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        message = f"{key!r} must be a list of strings"
        raise TypeError(message)
    return tuple(sorted(set(value)))


def _table(document: cabc.Mapping[str, object], key: str) -> cabc.Mapping[str, object]:
    """Read and validate a TOML table."""
    value = document.get(key, {})
    if not isinstance(value, dict):
        message = f"{key!r} must be a table"
        raise TypeError(message)
    return value


def _corrections(words: cabc.Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    """Validate and sort the explicit dictionary replacements."""
    corrections: list[tuple[str, str]] = []
    for key, value in _table(words, "corrections").items():
        if not isinstance(value, str):
            message = "word corrections must map strings to strings"
            raise TypeError(message)
        corrections.append((key, value))
    return tuple(sorted(corrections))


def _dictionary_from_text(text: str) -> Dictionary:
    """Parse and validate shared dictionary text."""
    document = tomllib.loads(text)
    schema = document.get("schema")
    if schema != SCHEMA_VERSION:
        message = f"unsupported dictionary schema {schema!r}"
        raise ValueError(message)
    oxford = _table(document, "oxford")
    words = _table(document, "words")
    patterns = _table(document, "patterns")
    files = _table(document, "files")
    return Dictionary(
        stems=_string_list(oxford, "stems"),
        accepted=_string_list(words, "accepted"),
        corrections=_corrections(words),
        ignore_patterns=_string_list(patterns, "ignore"),
        excluded_files=_string_list(files, "exclude"),
    )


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


def _toml_string(value: str) -> str:
    """Render a string using TOML-compatible JSON quoting."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _render_array(name: str, values: tuple[str, ...]) -> list[str]:
    """Render a deterministic TOML string array."""
    lines = [f"{name} = ["]
    lines.extend(f"    {_toml_string(value)}," for value in sorted(set(values)))
    lines.append("]")
    return lines


def render_typos_config(dictionary: Dictionary) -> str:
    """Render parse-checked TOML configuration.

    Parameters
    ----------
    dictionary : Dictionary
        Dictionary to expand.

    Returns
    -------
    str
        Deterministic configuration text.

    Raises
    ------
    ValueError
        Corrections conflict or the generated TOML is invalid.
    """
    lines = [
        "# Generated from the shared en-GB-oxendict dictionary.",
        "# Regenerate with scripts/generate_typos_config.py; do not edit by hand.",
        "",
        "[files]",
        *_render_array("extend-exclude", dictionary.excluded_files),
        "",
        "[default]",
        'locale = "en-gb"',
        *_render_array("extend-ignore-re", dictionary.ignore_patterns),
        "",
        "[default.extend-words]",
    ]
    lines.extend(
        f"{_toml_string(word)} = {_toml_string(correction)}"
        for word, correction in generate_word_mappings(dictionary).items()
    )
    rendered = "\n".join(lines) + "\n"
    tomllib.loads(rendered)
    return rendered

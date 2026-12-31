"""Translate shared dictionary TOML into spelling rules and render typos.toml.

The store and refresh modules use this adapter to validate source documents.
Oxford stems, accepted words and corrections become Dictionary entries.
The patterns.ignore and files.exclude lists become ignore_patterns and
excluded_files, which limit matching within text and across paths respectively.
"""

from __future__ import annotations

import collections.abc as cabc
import json

import tomllib

from .typos_dictionary import Dictionary, generate_word_mappings

SCHEMA_VERSION = 1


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


def dictionary_from_text(text: str) -> Dictionary:
    """Parse and validate shared dictionary text.

    Parameters
    ----------
    text : str
        Shared dictionary in TOML format.

    Returns
    -------
    Dictionary
        Validated vocabulary and exclusions.

    Raises
    ------
    ValueError
        Invalid TOML or unsupported schema.
    TypeError
        A table or entry has the wrong type.
    """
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

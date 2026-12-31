"""Dictionary normalization and typos configuration output contracts.

These tests exercise the pure functions in ``scripts.typos_rollout``. The
refresh command and Copier rendering are covered by neighbouring test modules.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from hypothesis import assume, given
from hypothesis import strategies as st

from scripts.typos_rollout import (
    Dictionary,
    generate_word_mappings,
    load_dictionary,
    merge_dictionaries,
    render_typos_config,
)

WORD = st.text(min_size=1, max_size=12)


@given(
    left=st.builds(
        Dictionary,
        stems=st.lists(WORD, max_size=8).map(tuple),
        accepted=st.lists(WORD, max_size=8).map(tuple),
        ignore_patterns=st.lists(WORD, max_size=8).map(tuple),
        excluded_files=st.lists(WORD, max_size=8).map(tuple),
    ),
    right=st.builds(
        Dictionary,
        stems=st.lists(WORD, max_size=8).map(tuple),
        accepted=st.lists(WORD, max_size=8).map(tuple),
        ignore_patterns=st.lists(WORD, max_size=8).map(tuple),
        excluded_files=st.lists(WORD, max_size=8).map(tuple),
    ),
)
def test_merge_sorts_and_deduplicates_entries(
    left: Dictionary, right: Dictionary
) -> None:
    """Merged string collections are sorted unique unions."""
    merged = merge_dictionaries(left, right)
    for field in ("stems", "accepted", "ignore_patterns", "excluded_files"):
        combined = getattr(left, field) + getattr(right, field)
        assert getattr(merged, field) == tuple(sorted(set(combined))), (
            f"merge did not normalize {field}"
        )


@given(
    left=st.dictionaries(WORD, WORD, max_size=5),
    right=st.dictionaries(WORD, WORD, max_size=5),
)
def test_non_conflicting_merge_is_order_independent(
    left: dict[str, str], right: dict[str, str]
) -> None:
    """Compatible overlays have the same merged result in either order."""
    assume(
        all(
            word not in right or right[word] == correction
            for word, correction in left.items()
        )
    )
    first = Dictionary(corrections=tuple(sorted(left.items())))
    second = Dictionary(corrections=tuple(sorted(right.items())))
    assert merge_dictionaries(first, second) == merge_dictionaries(second, first), (
        "non-conflicting dictionary order changed the merge result"
    )


@given(word=WORD, base_correction=WORD, local_correction=WORD)
def test_conflicting_overlay_is_rejected(
    word: str, base_correction: str, local_correction: str
) -> None:
    """Different corrections for the same word cannot silently overwrite."""
    assume(base_correction != local_correction)
    base = Dictionary(corrections=((word, base_correction),))
    local = Dictionary(corrections=((word, local_correction),))
    try:
        merge_dictionaries(base, local)
    except ValueError:
        pass
    else:
        raise AssertionError(f"conflicting corrections were accepted for {word!r}")


@given(
    accepted=st.sets(WORD, max_size=8),
    corrections=st.dictionaries(WORD, WORD, max_size=8),
)
def test_word_mappings_keep_accepted_and_explicit_entries(
    accepted: set[str], corrections: dict[str, str]
) -> None:
    """Accepted words and explicit corrections appear in generated mappings."""
    assume(accepted.isdisjoint(corrections))
    dictionary = Dictionary(
        accepted=tuple(sorted(accepted)), corrections=tuple(sorted(corrections.items()))
    )
    mappings = generate_word_mappings(dictionary)
    assert all(mappings[word] == word for word in accepted), (
        "an accepted word did not map to itself"
    )
    assert all(mappings[word] == value for word, value in corrections.items()), (
        "an explicit correction was lost"
    )


def test_oxford_stem_expands_expected_mapping() -> None:
    """A known British spelling stem gets its Oxford form."""
    mappings = generate_word_mappings(Dictionary(stems=("organ",)))
    assert mappings["organising"] == "organizing", (
        "the -ising stem expansion did not use Oxford spelling"
    )
    assert mappings["organizer"] == "organizer", "the Oxford form did not map to itself"


def test_generated_correction_conflict_is_rejected() -> None:
    """Explicit and stem-generated corrections cannot disagree."""
    dictionary = Dictionary(
        stems=("organ",), corrections=(("organising", "organising"),)
    )
    try:
        generate_word_mappings(dictionary)
    except ValueError:
        pass
    else:
        raise AssertionError("conflicting explicit and stem correction was accepted")


@given(
    accepted=st.sets(WORD, max_size=8),
    corrections=st.dictionaries(WORD, WORD, max_size=8),
    ignore_patterns=st.sets(WORD, max_size=5),
    excluded_files=st.sets(WORD, max_size=5),
)
def test_rendered_toml_is_deterministic_and_matches_output_contract(
    accepted: set[str],
    corrections: dict[str, str],
    ignore_patterns: set[str],
    excluded_files: set[str],
) -> None:
    """Rendered TOML is stable and its parsed tables match generated policy."""
    assume(accepted.isdisjoint(corrections))
    dictionary = Dictionary(
        accepted=tuple(sorted(accepted)),
        corrections=tuple(sorted(corrections.items())),
        ignore_patterns=tuple(ignore_patterns),
        excluded_files=tuple(excluded_files),
    )
    rendered = render_typos_config(dictionary)
    assert rendered == render_typos_config(dictionary), (
        "rendering was not deterministic"
    )
    parsed = tomllib.loads(rendered)
    assert parsed["default"]["locale"] == "en-gb", "generated locale changed"
    assert parsed["files"]["extend-exclude"] == sorted(excluded_files), (
        "generated file exclusions differ from the dictionary"
    )
    assert parsed["default"]["extend-ignore-re"] == sorted(ignore_patterns), (
        "generated ignore patterns differ from the dictionary"
    )
    assert parsed["default"]["extend-words"] == generate_word_mappings(dictionary), (
        "generated word table differs from the expanded dictionary"
    )


def test_load_dictionary_normalizes_source_and_rejects_bad_schema(
    tmp_path: Path,
) -> None:
    """Loading validates the schema and canonicalizes duplicate values."""
    source = tmp_path / "dictionary.toml"
    source.write_text(
        "schema = 1\n"
        "[oxford]\n"
        'stems = ["organ", "color", "organ"]\n'
        "[words]\n"
        'accepted = ["widget", "widget"]\n'
        "[words.corrections]\n"
        '"teh" = "the"\n'
        "[patterns]\n"
        'ignore = ["pattern-b", "pattern-a", "pattern-a"]\n'
        "[files]\n"
        'exclude = ["build", "build"]\n',
        encoding="utf-8",
    )
    loaded = load_dictionary(source)
    assert loaded == Dictionary(
        stems=("color", "organ"),
        accepted=("widget",),
        corrections=(("teh", "the"),),
        ignore_patterns=("pattern-a", "pattern-b"),
        excluded_files=("build",),
    ), "loaded dictionary was not normalized"

    source.write_text("schema = 2\n", encoding="utf-8")
    try:
        load_dictionary(source)
    except ValueError as error:
        assert "unsupported dictionary schema" in str(error), (
            "schema rejection did not explain the unsupported version"
        )
    else:
        raise AssertionError("unsupported dictionary schema was accepted")


def test_exact_overlay_output() -> None:
    """A small merged dictionary produces a complete usable typos configuration."""
    base = Dictionary(accepted=("rpm",), excluded_files=("dist",))
    overlay = Dictionary(corrections=(("teh", "the"),), ignore_patterns=("BUILD_ID",))
    merged = merge_dictionaries(base, overlay)
    expected = """# Generated from the shared en-GB-oxendict dictionary.
# Regenerate with scripts/generate_typos_config.py; do not edit by hand.

[files]
extend-exclude = [
    "dist",
]

[default]
locale = "en-gb"
extend-ignore-re = [
    "BUILD_ID",
]

[default.extend-words]
"rpm" = "rpm"
"teh" = "the"
"""
    assert render_typos_config(merged) == expected, "rendered overlay changed"


def test_spelling_rules_combine_in_memory() -> None:
    """Merge a base and local vocabulary without a serialized document."""
    base = Dictionary(stems=("organ",), accepted=("widget",))
    local = Dictionary(corrections=(("widgte", "widget"),))
    words = generate_word_mappings(merge_dictionaries(base, local))
    assert words["organise"] == "organize", "Oxford expansion was lost"
    assert words["widget"] == "widget", "The accepted spelling was lost"
    assert words["widgte"] == "widget", "The local correction was lost"

"""Read and atomically persist dictionary caches and freshness sidecars.

Typed cache states distinguish missing, invalid and usable dictionaries.
Filesystem failures propagate to the command caller. The generator writes
typos.toml through this same atomic storage boundary.
"""

from __future__ import annotations

import collections.abc as cabc
import dataclasses
import enum
import json
import pathlib
import tempfile

from .typos_codec import dictionary_from_text, render_typos_config
from .typos_dictionary import Dictionary


def load_dictionary(path: pathlib.Path) -> Dictionary:
    """Load a validated shared dictionary.

    Parameters
    ----------
    path : pathlib.Path
        UTF-8 TOML dictionary to read.

    Returns
    -------
    Dictionary
        Validated dictionary entries.

    Raises
    ------
    OSError
        The input cannot be read.
    ValueError, TypeError
        Encoding, TOML, schema or entry types are invalid.
    """
    return dictionary_from_text(path.read_text(encoding="utf-8"))


def _atomic_write(path: pathlib.Path, content: bytes) -> None:
    """Write *content* beside *path* and atomically replace the destination."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        delete=False, dir=path.parent, prefix=f".{path.name}."
    ) as stream:
        stream.write(content)
        temporary = pathlib.Path(stream.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_config(path: pathlib.Path, dictionary: Dictionary) -> None:
    """Atomically write validated generated configuration.

    Parameters
    ----------
    path : pathlib.Path
        Destination file.
    dictionary : Dictionary
        Entries to render.

    Returns
    -------
    None
        Configuration is written to the destination.

    Raises
    ------
    OSError
        Creating, writing or replacing the destination fails.
    ValueError
        Generated corrections conflict.
    """
    _atomic_write(path, render_typos_config(dictionary).encode())


def _read_metadata(path: pathlib.Path) -> dict[str, object]:
    """Read best-effort HTTP freshness metadata."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_metadata(
    path: pathlib.Path,
    metadata: cabc.Mapping[str, object],
) -> None:
    """Atomically write HTTP freshness metadata."""
    _atomic_write(path, (json.dumps(metadata, sort_keys=True) + "\n").encode())


class CacheStatus(enum.Enum):
    """Distinguish absent, malformed and usable dictionary bytes."""

    MISSING = "missing"
    INVALID = "invalid"
    VALID = "valid"


@dataclasses.dataclass(frozen=True)
class CacheState:
    """A cache read result, with a dictionary only for valid bytes."""

    status: CacheStatus
    dictionary: Dictionary | None = None


def load_cache(path: pathlib.Path) -> CacheState:
    """Read cache state while propagating environmental filesystem failures.

    Parameters
    ----------
    path : pathlib.Path
        Dictionary cache to inspect.

    Returns
    -------
    CacheState
        Missing, invalid or valid state with validated dictionary contents.

    Raises
    ------
    OSError
        A filesystem failure other than a missing file prevents reading.
    """
    try:
        dictionary = load_dictionary(path)
    except FileNotFoundError:
        return CacheState(CacheStatus.MISSING)
    except (TypeError, ValueError):
        return CacheState(CacheStatus.INVALID)
    return CacheState(CacheStatus.VALID, dictionary)

"""Read and atomically persist dictionary caches and freshness sidecars.

Typed cache states distinguish missing, invalid and usable dictionaries.
Filesystem failures propagate to the command caller. The generator writes
typos.toml through this same atomic storage boundary.
"""

from __future__ import annotations

import dataclasses
import enum
import json
import pathlib
import tempfile
import typing as typ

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


def atomic_write(path: pathlib.Path, content: bytes) -> None:
    """Write *content* beside *path* and atomically replace the destination."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            delete=False, dir=path.parent, prefix=f".{path.name}."
        ) as stream:
            temporary = pathlib.Path(stream.name)
            stream.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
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
    atomic_write(path, render_typos_config(dictionary).encode())


class CacheMetadata(typ.TypedDict, total=False):
    """Source identity and optional local or HTTP freshness validators."""

    source: str
    mtime_ns: int
    etag: str | None
    last_modified: str | None


def read_metadata(path: pathlib.Path) -> CacheMetadata:
    """Read local or remote validators, ignoring malformed fields."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    if not isinstance(value, dict) or not isinstance(value.get("source"), str):
        return {}
    saved: CacheMetadata = {"source": value["source"]}
    if type(value.get("mtime_ns")) is int:
        saved["mtime_ns"] = value["mtime_ns"]
    if isinstance(value.get("etag"), str):
        saved["etag"] = value["etag"]
    if isinstance(value.get("last_modified"), str):
        saved["last_modified"] = value["last_modified"]
    return saved


def write_metadata(
    path: pathlib.Path,
    metadata: CacheMetadata,
) -> None:
    """Atomically write local or remote freshness metadata."""
    atomic_write(path, (json.dumps(metadata, sort_keys=True) + "\n").encode())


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

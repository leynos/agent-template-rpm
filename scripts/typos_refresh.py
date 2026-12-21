"""Apply local and HTTP freshness and fallback policies to a cache store.

Saved validators apply only to a valid cache from the requested source.
Offline and transport failure policies select usable cached content, while
storage failures remain visible. generate_typos_config consumes RefreshResult.
"""

from __future__ import annotations

import collections.abc as cabc
import dataclasses
import pathlib
import urllib.error

from .typos_codec import dictionary_from_text
from .typos_dictionary import Dictionary
from .typos_http import (
    Fetch,
    HttpSource,
    fetch_dictionary,
    is_not_modified,
)
from .typos_store import (
    CacheStatus,
    _atomic_write,
    _read_metadata,
    _write_metadata,
    load_cache,
    load_dictionary,
)


@dataclasses.dataclass(frozen=True)
class _RefreshStatus:
    """Describe whether the untracked shared dictionary cache changed."""

    status: str
    cache: pathlib.Path


@dataclasses.dataclass(frozen=True)
class _CacheTargets:
    """Group the untracked dictionary cache and metadata sidecar paths."""

    cache: pathlib.Path
    metadata: pathlib.Path


def _local_cache_is_current(
    cache: pathlib.Path,
    saved: cabc.Mapping[str, object],
    source_name: str,
    source_mtime_ns: int,
) -> bool:
    """Return whether metadata proves a valid local-source cache is current."""
    saved_mtime = saved.get("mtime_ns")
    has_matching_source = saved.get("source") == source_name
    has_new_enough_mtime = (
        isinstance(saved_mtime, int) and source_mtime_ns <= saved_mtime
    )
    return (
        load_cache(cache).status is CacheStatus.VALID
        and has_matching_source
        and has_new_enough_mtime
    )


def _refresh_local(
    source: pathlib.Path,
    cache: pathlib.Path,
    metadata: pathlib.Path,
) -> _RefreshStatus:
    """Refresh from a local authoritative copy when it is newer."""
    source_stat = source.stat()
    source_name = str(source.resolve())
    saved = _read_metadata(metadata)
    if _local_cache_is_current(
        cache,
        saved,
        source_name,
        source_stat.st_mtime_ns,
    ):
        return _RefreshStatus("current", cache)
    content = source.read_bytes()
    dictionary_from_text(content.decode())
    _atomic_write(cache, content)
    _write_metadata(
        metadata,
        {"source": source_name, "mtime_ns": source_stat.st_mtime_ns},
    )
    return _RefreshStatus("refreshed", cache)


def _write_remote_cache(
    source: str,
    targets: _CacheTargets,
    content: bytes,
    headers: cabc.Mapping[str, str],
) -> _RefreshStatus:
    """Validate and atomically persist an HTTP dictionary response."""
    dictionary_from_text(content.decode())
    _atomic_write(targets.cache, content)
    _write_metadata(
        targets.metadata,
        {
            "source": source,
            "etag": headers.get("ETag"),
            "last_modified": headers.get("Last-Modified"),
        },
    )
    return _RefreshStatus("refreshed", targets.cache)


def _http_metadata(source: str, targets: _CacheTargets) -> dict[str, object]:
    """Use validators only for the current source and a usable cache."""
    saved = _read_metadata(targets.metadata)
    if saved.get("source") != source:
        return {}
    if load_cache(targets.cache).status is not CacheStatus.VALID:
        return {}
    return saved


def _fetch_dictionary(
    source: str, targets: _CacheTargets, fetch: Fetch
) -> _RefreshStatus:
    """Reuse a current dictionary or persist the new HTTPS response."""
    saved = _http_metadata(source, targets)
    response = fetch_dictionary(source, saved, fetch)
    if response.content is None:
        if load_cache(targets.cache).status is not CacheStatus.VALID:
            raise urllib.error.URLError("unchanged response without a usable cache")
        return _RefreshStatus("current", targets.cache)
    return _write_remote_cache(source, targets, response.content, response.headers)


def _refresh_http(
    source: str,
    targets: _CacheTargets,
    fetch: Fetch,
) -> _RefreshStatus:
    """Refresh a cache from a validated HTTPS source with stale fallback."""
    try:
        return _fetch_dictionary(source, targets, fetch)
    except urllib.error.URLError as error:
        if load_cache(targets.cache).status is not CacheStatus.VALID:
            raise
        if is_not_modified(error):
            return _RefreshStatus("current", targets.cache)
        return _RefreshStatus("stale-cache", targets.cache)


def _refresh_source(
    source: str | pathlib.Path | HttpSource,
    cache: pathlib.Path,
    *,
    metadata: pathlib.Path,
    offline: bool = False,
) -> _RefreshStatus:
    """Refresh the dictionary cache from an explicit source.

    Parameters
    ----------
    source : str, pathlib.Path or HttpSource
        HTTPS URL, local path, or HTTPS source with injected transport.
    cache : pathlib.Path
        Dictionary cache destination.
    metadata : pathlib.Path
        Freshness metadata destination.
    offline : bool
        Use the valid cache without contacting the source.

    Returns
    -------
    _RefreshStatus
        Status is current, refreshed, stale-cache or offline-cache.

    Raises
    ------
    OSError
        Filesystem access fails, no valid offline cache exists, or transport
        fails without a valid cache. Transport errors are URLError instances.
    ValueError, TypeError
        The source scheme or dictionary contents are invalid.
    """
    if offline:
        if load_cache(cache).status is not CacheStatus.VALID:
            message = f"no cached shared dictionary at {cache}"
            raise FileNotFoundError(message)
        return _RefreshStatus("offline-cache", cache)
    match source:
        case pathlib.Path():
            return _refresh_local(source, cache, metadata)
        case str():
            remote = HttpSource(source)
        case HttpSource():
            remote = source
    return _refresh_http(remote.url, _CacheTargets(cache, metadata), remote.fetch)


@dataclasses.dataclass(frozen=True)
class RefreshResult:
    """A completed refresh with validated dictionary contents."""

    status: str
    cache: pathlib.Path
    dictionary: Dictionary


def refresh_base(
    source: str | pathlib.Path | HttpSource,
    cache: pathlib.Path,
    *,
    metadata: pathlib.Path,
    offline: bool = False,
) -> RefreshResult:
    """Refresh a cache and return its validated dictionary contents.

    Parameters
    ----------
    source : str, pathlib.Path or HttpSource
        HTTPS URL, local source path or source with injected transport.
    cache : pathlib.Path
        Dictionary cache path.
    metadata : pathlib.Path
        Freshness sidecar path. Validators require a valid cache and a matching source.
    offline : bool
        Use an existing valid cache without contacting the source.

    Returns
    -------
    RefreshResult
        Validated dictionary and current, refreshed, stale-cache or offline-cache status.

    Raises
    ------
    FileNotFoundError
        With offline=True, the cache is missing or invalid.
    OSError
        A filesystem operation fails or no valid cache covers a transport failure.
    ValueError, TypeError
        The dictionary or source scheme is invalid.
    """
    result = _refresh_source(source, cache, metadata=metadata, offline=offline)
    return RefreshResult(result.status, cache, load_dictionary(cache))

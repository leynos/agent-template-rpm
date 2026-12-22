"""Apply local and HTTP freshness and fallback policies to a cache store.

Saved validators apply only to a valid cache from the requested source.
Offline and transport failure policies select usable cached content, while
storage failures remain visible. generate_typos_config consumes RefreshResult.
"""

from __future__ import annotations

import collections.abc as cabc
import dataclasses
import fcntl
import pathlib
import typing as typ

from .typos_codec import dictionary_from_text
from .typos_dictionary import Dictionary
from .typos_http import (
    Fetch,
    HttpSource,
    TransportFailure,
    fetch_dictionary,
    missing_content_error,
)
from .typos_store import (
    CacheMetadata,
    CacheStatus,
    atomic_write,
    load_cache,
    load_dictionary,
    read_metadata,
    write_metadata,
)

RefreshStatus = typ.Literal["current", "refreshed", "offline-cache", "stale-cache"]


@dataclasses.dataclass(frozen=True)
class _RefreshStatus:
    """Describe whether the untracked shared dictionary cache changed."""

    status: RefreshStatus
    cache: pathlib.Path


@dataclasses.dataclass(frozen=True)
class _CacheTargets:
    """Group the untracked dictionary cache and metadata sidecar paths."""

    cache: pathlib.Path
    metadata: pathlib.Path


def _local_cache_is_current(
    cache: pathlib.Path,
    saved: CacheMetadata,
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
    saved = read_metadata(metadata)
    if _local_cache_is_current(
        cache,
        saved,
        source_name,
        source_stat.st_mtime_ns,
    ):
        return _RefreshStatus("current", cache)
    content = source.read_bytes()
    dictionary_from_text(content.decode())
    metadata.unlink(missing_ok=True)
    atomic_write(cache, content)
    write_metadata(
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
    targets.metadata.unlink(missing_ok=True)
    atomic_write(targets.cache, content)
    write_metadata(
        targets.metadata,
        {
            "source": source,
            "etag": headers.get("ETag"),
            "last_modified": headers.get("Last-Modified"),
        },
    )
    return _RefreshStatus("refreshed", targets.cache)


def _matching_metadata(source: str, targets: _CacheTargets) -> CacheMetadata:
    """Use validators only for the current source and a usable cache."""
    saved = read_metadata(targets.metadata)
    if saved.get("source") != source:
        return {}
    if load_cache(targets.cache).status is not CacheStatus.VALID:
        return {}
    return saved


def _reuse_cache(
    source: str, targets: _CacheTargets, status: RefreshStatus, error: OSError
) -> _RefreshStatus:
    """Only reuse validated bytes when the transport supplied no dictionary."""
    if not _matching_metadata(source, targets):
        raise error
    return _RefreshStatus(status, targets.cache)


def _refresh_http(source: str, targets: _CacheTargets, fetch: Fetch) -> _RefreshStatus:
    """Reuse a current dictionary or persist the new HTTPS response."""
    saved = _matching_metadata(source, targets)
    response = fetch_dictionary(source, saved, fetch)
    if isinstance(response, TransportFailure):
        status: RefreshStatus = "current" if response.unchanged else "stale-cache"
        return _reuse_cache(source, targets, status, response.error)
    if response.content is None:
        return _reuse_cache(source, targets, "current", missing_content_error())
    return _write_remote_cache(source, targets, response.content, response.headers)


def _source_name(source: str | pathlib.Path | HttpSource) -> str:
    """Match the identity recorded by the local or HTTPS writer."""
    if isinstance(source, pathlib.Path):
        return str(source.resolve())
    return source.url if isinstance(source, HttpSource) else source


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
        Use the valid same-source cache without contacting the source.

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
        name = _source_name(source)
        if not _matching_metadata(name, _CacheTargets(cache, metadata)):
            raise FileNotFoundError(
                f"no cached shared dictionary at {cache} for this source"
            )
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

    status: RefreshStatus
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
        Use an existing valid same-source cache without contacting the source.

    Returns
    -------
    RefreshResult
        Validated dictionary and current, refreshed, stale-cache or offline-cache status.

    Raises
    ------
    FileNotFoundError
        With offline=True, the cache is missing, invalid or lacks matching source metadata.
    OSError
        A filesystem operation fails or no valid cache covers a transport failure.
    ValueError, TypeError
        The dictionary or source scheme is invalid.
    """
    # Lock a stable sibling because replacing the cache changes its inode.
    cache.parent.mkdir(parents=True, exist_ok=True)
    with cache.with_name(cache.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = _refresh_source(source, cache, metadata=metadata, offline=offline)
        return RefreshResult(result.status, cache, load_dictionary(cache))

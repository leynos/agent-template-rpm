"""Exercise dictionary refresh policy through fake transports and temporary caches.

pytest's tmp_path and monkeypatch fixtures isolate filesystem and network
boundaries. Tests cover refresh status, cache/source transitions and failures,
as well as the generator's read-only loading and pure rendering interfaces.
"""

from __future__ import annotations

import contextlib
import fcntl
import http.client
import io
import json
import urllib.request
from dataclasses import dataclass, field
from email.message import Message
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from scripts import generate_typos_config as generator
from scripts import typos_refresh, typos_store
from scripts import typos_rollout as rollout
from scripts.typos_store import read_metadata

PAYLOAD = b'schema = 1\n[words]\naccepted = ["rpmbuild"]\n'
URL = "https://example.org/dictionary.toml"


@dataclass
class Response:
    """Response fixture for an injected transport."""

    status: int = 200
    headers: dict[str, str] = field(default_factory=lambda: {"ETag": "revision-1"})

    def read(self) -> bytes:
        """Return a valid dictionary."""
        return PAYLOAD


def successful_fetch(
    request: Request,
) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
    """Supply the response without contacting a server."""
    assert request.full_url == URL, (
        f"transport received unexpected URL {request.full_url!r}"
    )
    return contextlib.nullcontext(Response())


def unavailable_fetch(
    request: Request,
) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
    """Report an unavailable network."""
    raise URLError("offline")


@pytest.mark.parametrize("command", ["refresh", "main"])
@pytest.mark.parametrize(
    "status", ["refreshed", "current", "stale-cache", "offline-cache"]
)
def test_refresh_statuses(tmp_path: Path, command: str, status: str) -> None:
    """Both boundaries support new, unchanged and offline caches."""
    cache = tmp_path / ".typos-oxendict-base.toml"
    metadata = tmp_path / ".typos-oxendict-base.json"
    if status != "refreshed":
        cache.write_bytes(PAYLOAD)
        metadata.write_text(json.dumps({"etag": "revision-1", "source": URL}))
    transport = unavailable_fetch if status == "stale-cache" else successful_fetch
    source = rollout.HttpSource(URL, transport)
    offline = status == "offline-cache"
    if command == "main":
        generated = generator.main(repository=tmp_path, source=source, offline=offline)
        result = generated.refresh
        assert generated.output == tmp_path / "typos.toml", (
            "main returned the wrong destination"
        )
        assert (tmp_path / "typos.toml").is_file(), (
            f"{command} did not write configuration for {status}"
        )
    else:
        result = rollout.refresh_base(source, cache, metadata=metadata, offline=offline)
    assert result.status == status, (
        f"{command} returned {result.status!r} for {status!r}"
    )
    assert rollout.load_dictionary(cache).accepted == ("rpmbuild",), (
        f"{command} produced an unexpected dictionary for {status}"
    )


def test_queries_are_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Queries neither modify files nor call the network."""
    (tmp_path / ".typos-oxendict-base.toml").write_bytes(PAYLOAD)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    def reject_network(*args: object, **kwargs: object) -> None:
        pytest.fail("query accessed network")

    monkeypatch.setattr("urllib.request.urlopen", reject_network)
    monkeypatch.setattr("urllib.request.build_opener", reject_network)
    assert generator.dictionary_from_cache(tmp_path).accepted == ("rpmbuild",), (
        "cache query returned unexpected accepted words"
    )
    assert generator.render_config(generator.dictionary_from_cache(tmp_path)), (
        "render query returned empty configuration"
    )
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before, (
        "query modified the input directory"
    )


def test_cache_read_error_is_visible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Environmental cache read errors survive the command boundary."""

    def fail_read(path: Path, encoding: str) -> str:
        raise PermissionError("cache unreadable")

    monkeypatch.setattr(Path, "read_text", fail_read)
    with pytest.raises(PermissionError, match="cache unreadable"):
        rollout.refresh_base(
            rollout.HttpSource(URL, unavailable_fetch),
            tmp_path / "cache",
            metadata=tmp_path / "metadata",
            offline=True,
        )


def test_explicit_local_source(tmp_path: Path) -> None:
    """A Path selects the filesystem, while a string must be HTTPS."""
    source = tmp_path / "source"
    source.write_bytes(PAYLOAD)
    cache = tmp_path / "cache"
    metadata = tmp_path / "metadata"
    assert (
        rollout.refresh_base(source, cache, metadata=metadata).status == "refreshed"
    ), "new local source did not refresh the cache"
    assert rollout.refresh_base(source, cache, metadata=metadata).status == "current", (
        "unchanged local source did not remain current"
    )
    with pytest.raises(ValueError, match="HTTPS"):
        rollout.refresh_base(str(source), cache, metadata=metadata)


def test_transport_failure_without_cache_raises(tmp_path: Path) -> None:
    """An unavailable network cannot succeed without a valid cache."""
    with pytest.raises(URLError):
        rollout.refresh_base(
            rollout.HttpSource(URL, unavailable_fetch),
            tmp_path / "cache",
            metadata=tmp_path / "metadata",
        )


@pytest.mark.parametrize("cached", [False, True])
def test_http_not_modified(tmp_path: Path, cached: bool) -> None:
    """HTTPError 304 requires a valid cache and retains its bytes."""
    cache = tmp_path / "cache"
    metadata = tmp_path / "metadata"
    metadata.write_text(json.dumps({"source": URL, "etag": "revision-1"}))
    if cached:
        cache.write_bytes(PAYLOAD)

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        raise HTTPError(URL, 304, "Not Modified", Message(), io.BytesIO())

    source = rollout.HttpSource(URL, fetch)
    if cached:
        result = rollout.refresh_base(source, cache, metadata=metadata)
        assert result.status == "current", "304 with a usable cache must remain current"
        assert cache.read_bytes() == PAYLOAD, "304 must not replace cached bytes"
    else:
        with pytest.raises(HTTPError):
            rollout.refresh_base(source, cache, metadata=metadata)


@pytest.mark.parametrize("scenario", ["missing-cache", "changed-url", "invalid-cache"])
def test_stale_validators_are_discarded(tmp_path: Path, scenario: str) -> None:
    """Validators cannot describe missing bytes or a different source."""
    cache = tmp_path / "cache"
    metadata = tmp_path / "metadata"
    metadata.write_text(json.dumps({"source": URL, "etag": "revision-1"}))
    current_url = URL
    if scenario == "changed-url":
        cache.write_bytes(PAYLOAD)
        current_url = "https://example.org/new-dictionary.toml"
    if scenario == "invalid-cache":
        cache.write_bytes(b"not toml")

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        assert not request.has_header("If-none-match"), f"{scenario} reused stale ETag"
        assert not request.has_header("If-modified-since"), (
            f"{scenario} reused stale date"
        )
        return contextlib.nullcontext(Response())

    result = rollout.refresh_base(
        rollout.HttpSource(current_url, fetch), cache, metadata=metadata
    )
    assert result.status == "refreshed", f"{scenario} must fetch a new dictionary"
    assert cache.read_bytes() == PAYLOAD, f"{scenario} did not repair the cache"


def test_undecodable_metadata_is_ignored(tmp_path: Path) -> None:
    """Invalid metadata encoding cannot prevent an unconditional refresh."""
    metadata = tmp_path / "metadata"
    metadata.write_bytes(b"\xff")
    result = rollout.refresh_base(
        rollout.HttpSource(URL, successful_fetch), tmp_path / "cache", metadata=metadata
    )
    assert result.status == "refreshed", "invalid UTF-8 metadata must be replaced"


@pytest.mark.parametrize(
    "error",
    [TimeoutError("read timed out"), http.client.IncompleteRead(b"partial", 100)],
)
def test_truncated_response_retains_cache(tmp_path: Path, error: Exception) -> None:
    """IncompleteRead is a transport failure covered by a valid cache."""

    class TruncatedResponse(Response):
        def read(self) -> bytes:
            raise error

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        return contextlib.nullcontext(TruncatedResponse())

    cache = tmp_path / "cache"
    cache.write_bytes(PAYLOAD)
    (tmp_path / "metadata").write_text(json.dumps({"source": URL}))
    result = rollout.refresh_base(
        rollout.HttpSource(URL, fetch), cache, metadata=tmp_path / "metadata"
    )
    assert result.status == "stale-cache", "truncated HTTP response must use the cache"
    assert cache.read_bytes() == PAYLOAD, "truncated bytes replaced the valid cache"


@pytest.mark.parametrize("scheme", ["http", "ftp"])
def test_https_redirect_rejects_downgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scheme: str
) -> None:
    """A downgrade redirect is rejected before contacting its destination."""
    original_builder = urllib.request.build_opener
    contacted: list[str] = []

    class Redirect(urllib.request.HTTPSHandler):
        def https_open(self, request: Request) -> http.client.HTTPResponse:
            headers = Message()
            headers["Location"] = f"{scheme}://example.org/insecure.toml"
            return self.parent.error(
                "https", request, io.BytesIO(), 302, "Found", headers
            )

    class Insecure(urllib.request.HTTPHandler):
        def http_open(self, request: Request) -> http.client.HTTPResponse:
            contacted.append(request.full_url)
            pytest.fail("insecure redirect destination was contacted")

    def build_opener(
        *handlers: urllib.request.BaseHandler,
    ) -> urllib.request.OpenerDirector:
        return original_builder(*handlers, Redirect(), Insecure())

    monkeypatch.setattr(urllib.request, "build_opener", build_opener)
    cache = tmp_path / "cache"
    with pytest.raises(URLError, match="HTTPS"):
        rollout.refresh_base(URL, cache, metadata=tmp_path / "metadata")
    assert not contacted, "the opener contacted the insecure redirect"
    assert not cache.exists(), "redirected payload was cached"


def test_metadata_permission_error_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Best-effort metadata decoding must preserve filesystem errors."""
    original_read = Path.read_text
    metadata = tmp_path / "metadata"

    def read(path: Path, encoding: str | None = None) -> str:
        if path == metadata:
            raise PermissionError("metadata unreadable")
        return original_read(path, encoding=encoding)

    monkeypatch.setattr(Path, "read_text", read)
    with pytest.raises(PermissionError, match="metadata unreadable"):
        rollout.refresh_base(
            rollout.HttpSource(URL, successful_fetch),
            tmp_path / "cache",
            metadata=metadata,
        )


def test_refresh_source_cache_transition_sequence(tmp_path: Path) -> None:
    """Validators follow the source and usable cache through a refresh sequence."""
    cache = tmp_path / "cache"
    metadata = tmp_path / "metadata"
    current_url = URL
    expected_validator = False
    observed: list[tuple[str, bool]] = []

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        conditional = request.has_header("If-none-match")
        observed.append((request.full_url, conditional))
        assert conditional == expected_validator, (
            f"unexpected validators at {observed!r}"
        )
        return contextlib.nullcontext(Response())

    for transition in [
        "initial",
        "reuse",
        "delete-cache",
        "reuse",
        "change-source",
        "reuse",
        "corrupt-cache",
        "reuse",
    ]:
        match transition:
            case "delete-cache":
                cache.unlink()
                expected_validator = False
            case "change-source":
                current_url = "https://example.org/replacement.toml"
                expected_validator = False
            case "corrupt-cache":
                cache.write_bytes(b"not a dictionary")
                expected_validator = False
            case "initial":
                expected_validator = False
            case "reuse":
                expected_validator = True
        result = rollout.refresh_base(
            rollout.HttpSource(current_url, fetch), cache, metadata=metadata
        )
        expected_status = "current" if expected_validator else "refreshed"
        assert result.status == expected_status, (
            f"{transition} returned {result.status}"
        )
        assert result.dictionary.accepted == ("rpmbuild",), (
            f"{transition} returned wrong bytes"
        )
    assert len(observed) == 8, "the refresh sequence omitted a transport observation"


def test_typed_cache_states(tmp_path: Path) -> None:
    """Cache reads distinguish missing, corrupt and valid input states."""
    cache = tmp_path / "cache"
    assert rollout.load_cache(cache).status is rollout.CacheStatus.MISSING, (
        "missing cache was not identified"
    )
    cache.write_text("invalid")
    assert rollout.load_cache(cache).status is rollout.CacheStatus.INVALID, (
        "corrupt cache was not identified"
    )
    cache.write_bytes(PAYLOAD)
    state = rollout.load_cache(cache)
    assert state.status is rollout.CacheStatus.VALID, "valid cache was not identified"
    assert state.dictionary is not None, "valid cache lacks a dictionary"
    assert state.dictionary.accepted == ("rpmbuild",), (
        "cache state has wrong dictionary"
    )


def test_metadata_rejects_malformed_validators(tmp_path: Path) -> None:
    """Keep valid validators without trusting unrelated JSON values."""
    path = tmp_path / "metadata"
    path.write_text(
        json.dumps(
            {
                "source": URL,
                "etag": "revision-1",
                "last_modified": [],
                "mtime_ns": True,
            }
        )
    )
    assert read_metadata(path) == {"source": URL, "etag": "revision-1"}, (
        "Only typed freshness validators should cross the storage boundary"
    )


def test_changed_etag_overrides_matching_date(tmp_path: Path) -> None:
    """A changed entity tag requires consuming the response body."""
    cache = tmp_path / "cache"
    cache.write_bytes(b"schema = 1")
    metadata = tmp_path / "metadata"
    date = "Mon, 05 Jan 2026 00:00:00 GMT"
    metadata.write_text(
        json.dumps({"source": URL, "etag": "old", "last_modified": date})
    )

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        assert request.get_header("If-none-match") == "old", (
            "Missing original validator"
        )
        return contextlib.nullcontext(
            Response(headers={"ETag": "new", "Last-Modified": date})
        )

    result = rollout.refresh_base(
        rollout.HttpSource(URL, fetch), cache, metadata=metadata
    )
    assert result.status == "refreshed", "A changed ETag was ignored"
    assert cache.read_bytes() == PAYLOAD, "A matching date hid new bytes"


def test_refresh_holds_lock_through_final_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second writer cannot acquire the cache while results are being read."""
    cache = tmp_path / "cache"
    lock = tmp_path / "cache.lock"
    original = typos_refresh.load_dictionary
    observed = []

    def load(path: Path) -> rollout.Dictionary:
        with lock.open("a") as other, pytest.raises(BlockingIOError):
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        observed.append(path)
        return original(path)

    monkeypatch.setattr(typos_refresh, "load_dictionary", load)
    rollout.refresh_base(
        rollout.HttpSource(URL, successful_fetch), cache, metadata=tmp_path / "meta"
    )
    assert observed == [cache], "The final dictionary load escaped the lock probe"
    with lock.open("a") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)


@pytest.mark.parametrize("remote", [True, False])
def test_failed_metadata_write_invalidates_previous_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, remote: bool
) -> None:
    """A failed sidecar write cannot pair old validators with new bytes."""
    cache = tmp_path / "cache"
    metadata = tmp_path / "metadata"
    metadata.write_text(json.dumps({"source": "old", "etag": "old"}))
    local = tmp_path / "source"
    local.write_bytes(PAYLOAD)

    def fail(*args: object) -> None:
        raise OSError("metadata write failed")

    monkeypatch.setattr(typos_refresh, "write_metadata", fail)
    source = rollout.HttpSource(URL, successful_fetch) if remote else local
    with pytest.raises(OSError, match="metadata write failed"):
        rollout.refresh_base(source, cache, metadata=metadata)
    assert cache.read_bytes() == PAYLOAD, "The fixture did not replace the cache"
    assert not metadata.exists(), "Stale validators survived replacement"


def test_failed_temporary_write_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failure while writing must preserve the original and remove scratch."""
    destination = tmp_path / "destination"
    destination.write_bytes(b"old")
    stream = typos_store.tempfile.NamedTemporaryFile(dir=tmp_path, delete=False)
    monkeypatch.setattr(stream, "write", Mock(side_effect=OSError("write failed")))
    monkeypatch.setattr(
        typos_store.tempfile, "NamedTemporaryFile", Mock(return_value=stream)
    )
    with pytest.raises(OSError, match="write failed"):
        typos_store.atomic_write(destination, b"new")
    assert destination.read_bytes() == b"old", "A failed write replaced the destination"
    assert list(tmp_path.iterdir()) == [destination], "Temporary file leaked"


@pytest.mark.parametrize("saved", [None, "https://example.org/other"])
@pytest.mark.parametrize("mode", ["offline", "failure", "unchanged"])
def test_cache_requires_source_identity(
    tmp_path: Path, saved: str | None, mode: str
) -> None:
    """Neither missing nor mismatched metadata authorizes cached bytes."""
    cache = tmp_path / "cache"
    cache.write_bytes(PAYLOAD)
    metadata = tmp_path / "metadata"
    if saved:
        metadata.write_text(json.dumps({"source": saved}))

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        assert mode != "offline", "Offline mode contacted the server"
        if mode == "unchanged":
            return contextlib.nullcontext(Response(status=304))
        return unavailable_fetch(request)

    with pytest.raises(FileNotFoundError if mode == "offline" else URLError):
        rollout.refresh_base(
            rollout.HttpSource(URL, fetch),
            cache,
            metadata=metadata,
            offline=mode == "offline",
        )
    assert cache.read_bytes() == PAYLOAD, "A rejected fallback replaced the cache"

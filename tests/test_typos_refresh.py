"""Dictionary queries preserve inputs and commands expose transport failures."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request

import pytest

from scripts import generate_typos_config as generator
from scripts import typos_rollout as rollout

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
    assert request.full_url == URL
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
        metadata.write_text('{"etag": "revision-1"}')
    transport = unavailable_fetch if status == "stale-cache" else successful_fetch
    source = rollout.HttpSource(URL, transport)
    offline = status == "offline-cache"
    if command == "main":
        result = generator.main(repository=tmp_path, source=source, offline=offline)
        assert (tmp_path / "typos.toml").is_file()
    else:
        result = rollout.refresh_base(source, cache, metadata=metadata, offline=offline)
    assert result.status == status
    assert rollout.load_dictionary(cache).accepted == ("rpmbuild",)


def test_queries_are_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Queries neither modify files nor call the network."""
    (tmp_path / ".typos-oxendict-base.toml").write_bytes(PAYLOAD)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    def reject_network(*args: object, **kwargs: object) -> None:
        pytest.fail("query accessed network")

    monkeypatch.setattr("urllib.request.urlopen", reject_network)
    assert generator.dictionary_from_cache(tmp_path).accepted == ("rpmbuild",)
    assert generator.render_config(tmp_path)
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before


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
    assert rollout.refresh_base(source, cache, metadata=metadata).status == "refreshed"
    assert rollout.refresh_base(source, cache, metadata=metadata).status == "current"
    with pytest.raises(ValueError, match="HTTPS"):
        rollout.refresh_base(str(source), cache, metadata=metadata)


def test_response_read_failure_uses_cache(tmp_path: Path) -> None:
    """A timeout while consuming the response retains a usable cache."""

    class InterruptedResponse(Response):
        def read(self) -> bytes:
            raise TimeoutError("read timed out")

    def fetch(
        request: Request,
    ) -> contextlib.AbstractContextManager[rollout.DictionaryResponse]:
        return contextlib.nullcontext(InterruptedResponse(headers={"ETag": "new"}))

    cache = tmp_path / "cache"
    cache.write_bytes(PAYLOAD)
    result = rollout.refresh_base(
        rollout.HttpSource(URL, fetch), cache, metadata=tmp_path / "metadata"
    )
    assert result.status == "stale-cache"
    assert cache.read_bytes() == PAYLOAD


def test_transport_failure_without_cache_raises(tmp_path: Path) -> None:
    """An unavailable network cannot succeed without a valid cache."""
    with pytest.raises(URLError):
        rollout.refresh_base(
            rollout.HttpSource(URL, unavailable_fetch),
            tmp_path / "cache",
            metadata=tmp_path / "metadata",
        )

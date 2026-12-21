"""Adapt HTTPS requests and responses for dictionary refresh.

This module owns validators, redirect enforcement and transport exception
normalization. It performs no cache writes. The refresh policy receives Fetch
as an injectable dependency and decides when response bytes replace a cache.
"""

from __future__ import annotations

import collections.abc as cabc
import contextlib
import dataclasses
import email.utils
import http.client
import typing as typ
import urllib.error
import urllib.parse
import urllib.request

HTTP_NOT_MODIFIED = 304


def _remote_is_not_newer(
    saved: cabc.Mapping[str, object],
    headers: cabc.Mapping[str, str],
) -> bool:
    """Return whether HTTP validators prove the response is not newer."""
    etag = headers.get("ETag")
    if etag is not None and etag == saved.get("etag"):
        return True
    modified = headers.get("Last-Modified")
    saved_modified = saved.get("last_modified")
    if not isinstance(modified, str) or not isinstance(saved_modified, str):
        return False
    try:
        return email.utils.parsedate_to_datetime(
            modified
        ) <= email.utils.parsedate_to_datetime(saved_modified)
    except (TypeError, ValueError):
        return modified == saved_modified


def _conditional_headers(saved: cabc.Mapping[str, object]) -> dict[str, str]:
    """Build conditional HTTP headers from persisted validators."""
    headers = {}
    etag = saved.get("etag")
    modified = saved.get("last_modified")
    if isinstance(etag, str):
        headers["If-None-Match"] = etag
    if isinstance(modified, str):
        headers["If-Modified-Since"] = modified
    return headers


def _https_request(
    source: str,
    headers: cabc.Mapping[str, str],
) -> urllib.request.Request:
    """Build a request after constraining the shared source to HTTPS."""
    if urllib.parse.urlsplit(source).scheme != "https":
        message = f"shared dictionary URL must use HTTPS: {source}"
        raise ValueError(message)
    return urllib.request.Request(source, headers=dict(headers))


class DictionaryResponse(typ.Protocol):
    """HTTP response fields consumed by dictionary refresh."""

    status: int

    @property
    def headers(self) -> cabc.Mapping[str, str]:
        """HTTP freshness validators."""
        ...

    def read(self) -> bytes:
        """Read the dictionary payload."""
        ...


Fetch = typ.Callable[
    [urllib.request.Request], contextlib.AbstractContextManager[DictionaryResponse]
]


class _HttpsOnly(urllib.request.BaseHandler):
    """Reject non-HTTPS requests before the opener contacts any hop."""

    def default_open(self, request: urllib.request.Request) -> None:
        """Check each URL before dispatching to any protocol handler."""
        if request.type != "https":
            raise urllib.error.URLError("dictionary redirects must use HTTPS")


def fetch_https(
    request: urllib.request.Request,
) -> contextlib.AbstractContextManager[DictionaryResponse]:
    """Open a request with HTTPS enforced on every redirect hop.

    Parameters
    ----------
    request : urllib.request.Request
        Dictionary request built by _https_request.

    Returns
    -------
    AbstractContextManager[DictionaryResponse]
        Response context consumed by the refresh command.

    Raises
    ------
    urllib.error.URLError
        Transport fails or a redirect attempts an insecure scheme.
    """
    try:
        return urllib.request.build_opener(_HttpsOnly()).open(request, timeout=30.0)
    except urllib.error.URLError:
        raise
    except (OSError, http.client.HTTPException) as error:
        raise urllib.error.URLError(error) from error


@dataclasses.dataclass(frozen=True)
class HttpSource:
    """An explicit HTTPS source with its transport dependency."""

    url: str
    fetch: Fetch = fetch_https


@dataclasses.dataclass(frozen=True)
class RemoteContent:
    """New dictionary bytes, or no bytes when validators show no change."""

    content: bytes | None
    headers: cabc.Mapping[str, str]


def _fetch_dictionary(
    source: str, saved: cabc.Mapping[str, object], fetch: Fetch
) -> RemoteContent:
    """Return remote bytes or an unchanged outcome without touching storage.

    Parameters
    ----------
    source : str
        HTTPS dictionary URL.
    saved : Mapping[str, object]
        Validators scoped by the caller to a matching source and valid cache.
    fetch : Fetch
        Injected response transport.

    Returns
    -------
    RemoteContent
        New content bytes or an unchanged outcome and response validators.

    Raises
    ------
    ValueError
        The initial source does not use HTTPS.
    urllib.error.URLError
        Opening or reading the remote response fails.
    """
    request = _https_request(source, _conditional_headers(saved))
    with fetch(request) as response:
        if response.status == HTTP_NOT_MODIFIED:
            return RemoteContent(None, response.headers)
        if _remote_is_not_newer(saved, response.headers):
            return RemoteContent(None, response.headers)
        try:
            content = response.read()
        except (OSError, http.client.HTTPException) as error:
            raise urllib.error.URLError(error) from error
        return RemoteContent(content, response.headers)


@dataclasses.dataclass(frozen=True)
class TransportFailure:
    """Preserve the original exception when a cache cannot cover the failure."""

    error: OSError
    unchanged: bool


def fetch_dictionary(
    source: str, saved: cabc.Mapping[str, object], fetch: Fetch
) -> RemoteContent | TransportFailure:
    """Translate transport failures into outcomes for the cache policy.

    A 304 exception means the saved content is current. Without usable
    content the caller must propagate the original error in either case.
    Invalid source schemes continue to raise ValueError.
    """
    try:
        return _fetch_dictionary(source, saved, fetch)
    except urllib.error.URLError as error:
        unchanged = (
            isinstance(error, urllib.error.HTTPError)
            and error.code == HTTP_NOT_MODIFIED
        )
        return TransportFailure(error, unchanged)


def missing_content_error() -> OSError:
    """Return the transport error for an unchanged response without cached data."""
    return urllib.error.URLError("unchanged response without a usable cache")

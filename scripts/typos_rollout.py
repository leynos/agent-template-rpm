"""Expose the dictionary maintenance API used by generate_typos_config.

typos_dictionary owns spelling rules and typos_codec translates TOML.
typos_store owns dictionary and metadata persistence. typos_http owns HTTPS and
validator interpretation, and typos_refresh applies local/remote freshness
and offline fallback policy. The generator uses .typos-oxendict-base.toml and
.typos-oxendict-base.json as cache and metadata sidecars before writing typos.toml.
"""

from .typos_codec import SCHEMA_VERSION, render_typos_config
from .typos_dictionary import (
    SUFFIX_PAIRS,
    Dictionary,
    generate_word_mappings,
    merge_dictionaries,
)
from .typos_http import DictionaryResponse, Fetch, HttpSource, fetch_https
from .typos_refresh import RefreshResult, refresh_base
from .typos_store import (
    CacheState,
    CacheStatus,
    load_cache,
    load_dictionary,
    write_config,
)

__all__ = [
    "SCHEMA_VERSION",
    "SUFFIX_PAIRS",
    "CacheState",
    "CacheStatus",
    "Dictionary",
    "DictionaryResponse",
    "Fetch",
    "HttpSource",
    "RefreshResult",
    "fetch_https",
    "generate_word_mappings",
    "load_cache",
    "load_dictionary",
    "merge_dictionaries",
    "refresh_base",
    "render_typos_config",
    "write_config",
]

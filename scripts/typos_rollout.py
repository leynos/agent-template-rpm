"""Expose the dictionary maintenance API used by generate_typos_config.

Pure parsing, merging and rendering live in typos_dictionary. typos_store owns
atomic dictionary and JSON metadata persistence. typos_http owns HTTPS and
validator interpretation, and typos_refresh applies local/remote freshness
and offline fallback policy. The generator uses .typos-oxendict-base.toml and
.typos-oxendict-base.json as cache and metadata sidecars before writing typos.toml.
"""

from .typos_dictionary import SCHEMA_VERSION as SCHEMA_VERSION
from .typos_dictionary import SUFFIX_PAIRS as SUFFIX_PAIRS
from .typos_dictionary import Dictionary as Dictionary
from .typos_dictionary import generate_word_mappings as generate_word_mappings
from .typos_dictionary import merge_dictionaries as merge_dictionaries
from .typos_dictionary import render_typos_config as render_typos_config
from .typos_http import DictionaryResponse as DictionaryResponse
from .typos_http import Fetch as Fetch
from .typos_http import HttpSource as HttpSource
from .typos_http import fetch_https as fetch_https
from .typos_refresh import RefreshResult as RefreshResult
from .typos_refresh import refresh_base as refresh_base
from .typos_store import CacheState as CacheState
from .typos_store import CacheStatus as CacheStatus
from .typos_store import load_cache as load_cache
from .typos_store import load_dictionary as load_dictionary
from .typos_store import write_config as write_config

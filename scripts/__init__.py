"""Maintain this repository's shared Oxford spelling configuration.

The generator refreshes the dictionary and writes typos.toml. typos_dictionary
owns spelling rules, typos_codec translates TOML, typos_store owns persistence,
typos_http handles remote sources, and typos_refresh applies cache policy.
typos_rollout exposes the public API consumed by the generator and tests.
"""

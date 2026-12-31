# Developer's guide

This guide covers the layout of the template repository and the conventions
that keep the rendered output working. For what a generated repository
contains, see the [README](../README.md).

______________________________________________________________________

## Requirements

- `uv` (the parent gates run through `uvx`; no managed virtual environment)
- `copier` >= 9 (pulled in by `uvx` for the tests)
- `python3`
- Python 3.13 or later for `scripts/generate_typos_config.py`, which runs
  through `uv run`.

The parent tests skip, rather than fail, when an optional gate tool is
missing: `shellcheck`, `tmt` and `actionlint` each guard their own test.
Install all three to exercise the full suite locally.

______________________________________________________________________

## Spelling configuration

`make spelling` uses the typos version pinned by `TYPOS_VERSION` in the
Makefile (currently 1.48.0). Refreshing the shared en-GB-oxendict dictionary
needs network access. A valid cached copy permits the check to run offline.

`scripts/generate_typos_config.py` is the command-line entry point.
`scripts/typos_rollout.py` re-exports the public API from five modules for
the generator and tests.

- `typos_dictionary.py` owns `Dictionary`, `merge_dictionaries` and
  `generate_word_mappings`.
- `typos_codec.py` validates dictionary TOML with `dictionary_from_text` and
  produces the tool configuration with `render_typos_config`.
- `typos_store.py` owns `load_cache`, `load_dictionary` and `write_config`,
  including atomic dictionary and metadata persistence. The refresh policy
  uses `atomic_write`, `read_metadata` and `write_metadata` for storage.
  `CacheMetadata` describes the source and validated freshness fields.
- `typos_http.py` handles HTTPS requests and response validators. It returns
  a `TransportFailure` when the cache policy must decide whether to reuse
  saved data or raise the original error.
- `typos_refresh.py` owns `refresh_base`, local and remote freshness checks
  and offline fallback.

Refreshes take an exclusive lock on a stable `.lock` sibling from metadata
lookup through the final dictionary read. They invalidate old validators
before replacing the cache. A changed ETag overrides a matching date.

The
untracked `.typos-oxendict-base.toml` file stores the shared dictionary, and
`.typos-oxendict-base.json` stores its source and HTTP freshness metadata. A
matching local source or matching HTTP validators avoid replacing the cache.
`refresh_base` accepts a local `Path` or an HTTPS source. Offline mode, unchanged responses
and transport failures can reuse a valid cache only when its metadata
identifies the requested source. Missing or mismatched metadata prevents
reuse. Filesystem errors propagate to the
caller. `load_dictionary` and `merge_dictionaries` prepare the input for
`generate_word_mappings` and `render_typos_config`. Only `write_config`
publishes the resulting configuration.

The Makefile targets are `test` (parent pytest suite), `lint` (Ruff),
`check-fmt` (Ruff format check), `fmt` (Ruff formatting), `typecheck` (mypy),
`spelling` (dictionary refresh and Markdown check) and `help` (target list).
`requirements.txt` records the parent pytest, pytest-copier, Hypothesis and Syrupy
dependencies for local development. The Makefile declares test dependencies
through `uvx` directly and does not install from this file.

______________________________________________________________________

## Layout

- `copier.yaml`: the questionnaire and the Jinja environment options.
- `template/`: everything rendered into a generated repository. Files ending
  `.jinja` are rendered; the rest are copied verbatim. Path components may
  themselves be Jinja expressions, which is how per-target plans and the
  spec filename are produced.
- `tests/`: `pytest-copier` tests that render projects and assert properties
  of the output.
- `scripts/typos_rollout.py` re-exports the dictionary maintenance API.
- `scripts/typos_dictionary.py` merges dictionaries and expands spelling rules.
- `scripts/typos_codec.py` reads dictionary TOML and renders typos configuration.
- `scripts/typos_store.py` reads and writes dictionaries and metadata.
- `scripts/typos_http.py` handles HTTPS and response validators.
- `scripts/typos_refresh.py` chooses between a refresh and cached data.
- `typos.toml`: generated from the estate-wide dictionary and
  `typos.local.toml`. Add only narrow product-name or fixture exceptions to
  the overlay, then regenerate with `uv run scripts/generate_typos_config.py`.

______________________________________________________________________

## Jinja and the two escaping hazards

Templating shell and YAML with Jinja has exactly two sharp edges here, and
both are handled centrally.

**Bash parameter expansion.** `${#array[@]}` and `${#string}` begin with
`{#`, which is Jinja's default comment opener; a template containing one
fails to parse with "Missing end of comment tag". Rather than escaping every
occurrence, `copier.yaml` moves the comment delimiters:

```yaml
_envops:
  comment_start_string: '[#'
  comment_end_string: '#]'
```

Shell and Python never produce `[#`, so nothing else needs to change.
Jinja comments in this template's own files must use the new delimiters.

**GitHub Actions expressions.** `${{ matrix.target }}` is valid Jinja and
would be evaluated — and then fail, because `matrix` is undefined. The
workflow templates therefore compute their Jinja values in a one-line
preamble, wrap the entire body in `{% raw %}`, and close and reopen the raw
block only where a value is genuinely interpolated:

```jinja
{% set targets = [] %}...{% raw %}
        target: [{% endraw %}{{ targets | join(', ') }}{% raw %}]
```

`tests/test_targets.py` asserts that `${{ ... }}` survives rendering, so a
regression here fails the build rather than shipping a broken workflow.

______________________________________________________________________

## What the tests assert

`tests/test_rendering.py` covers the questionnaire's effect on the output:
which files appear, what reaches the spec, and how `package_epoch`,
`is_noarch` and `build_system` change it.

`tests/test_targets.py` covers target selection. A distribution that is
switched off must leave no plan, no make target and no CI matrix entry —
a stray reference would otherwise fail much later, in a container, for a
reason that looks nothing like the cause.

`tests/test_build_contract.py` guards the invariants the source project
earned the hard way: the tarball URL never reaches a log statement, the
build refuses to run without a checksum, no `|| true` masks a failure that
matters, the package identity is threaded consistently through both host-
side suites, and `PUBLISH_MV` scopes to exactly the two publication moves.

`tests/test_generated_gates.py` runs the generated project's own public
gates — `make unit`, `shellcheck`, `tmt lint`, `actionlint` — against a
fresh render. These are the tests that would catch a template that produces
syntactically valid but non-working output.

______________________________________________________________________

## Adding a question

1. Add it to `copier.yaml` with a `help` string and, where the answer is not
   obvious, a `placeholder`.
2. Add it to `DEFAULT_ANSWERS` in `tests/helpers.py`, so every existing test
   keeps rendering.
3. Use it in `template/`.
4. Add a test that proves the answer changes the output — including the
   negative case, if the question can switch something off.

Questions that only apply when another is set should use `when:`, so the
questionnaire does not ask for a Rocky Linux release when Rocky is
disabled.

______________________________________________________________________

## Keeping in step with the source project

The build script, host-side test suite and bounded model check were ported
from [bash-completions-rpm](https://github.com/leynos/bash-completions-rpm)
and generalized: the validation step requires one binary RPM and one source
RPM rather than that project's specific subpackages, and the container build
resolves `BuildRequires:` with `dnf builddep` instead of a hard-coded list.
When a fix lands there, port it here and add the parent test that proves it
in the rendered output.

## Reviewing generated output

The generated build stages RPMs before publishing them under a target lock.
It uses `RENAME_EXCHANGE` where available. The fallback moves the old output
aside and restores it if promotion fails. FIFO handshakes in the shell suite
control races with other builds and cleanup. The bounded state-space check
exercises further schedules with a reproducible seed.

Review the focused fixtures in `tests/snapshots/` when changing the generated
spec or diagnostics. They cover build system, architecture and epoch variants
and the order and keys of build events. Keep variable identifiers, timings
and download credentials out of the fixtures. Check the semantic assertions
alongside any intentional snapshot changes.

## Parent CI and local checks

The `template-tests` job in `.github/workflows/ci.yml` runs on Ubuntu 24.04.
It sets up uv, installs the YAML lint tools and tmt, and checks that tmt,
actionlint and ShellCheck are available before running `make test`, `make lint` and `make check-fmt`.
`make lint` also runs `yamllint --strict` over every tracked YAML file and
`actionlint` over the workflows. Run `make typecheck` and `make spelling` locally before committing. The parent
has no Markdown lint gate. The unused parent configuration was removed.
The generated `.markdownlint-cli2.jsonc` supplies formatting rules for
downstream maintainers who run `markdownlint-cli2` manually.

The `slow` pytest marker in `pytest.ini` identifies generated project gates.
Use `make test` for the whole suite, `PYTEST_ADDOPTS='-m slow' make test`
for just those gates, or `PYTEST_ADDOPTS='-m "not slow"' make test` to omit
them during development. The full suite includes Hypothesis checks for
dictionary merging and rendered TOML.

The spelling generator's `main` accepts a `source` (a local path or HTTPS
source) and an `offline` flag. The command line uses the shared HTTPS source
and allows network access by default. The refresh status records the outcome.

| Status | Meaning |
| --- | --- |
| `refreshed` | A validated dictionary replaced the cache. |
| `current` | The existing cache matches the source. |
| `stale-cache` | A transport failure left a usable cached copy. |
| `offline-cache` | Offline mode used the cache without contacting the source. |

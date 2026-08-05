# Developer's guide

This guide covers the layout of the template repository and the conventions
that keep the rendered output working. For what a generated repository
contains, see the [README](../README.md).

______________________________________________________________________

## Requirements

- `uv` (the parent gates run through `uvx`; no managed virtual environment)
- `copier` >= 9 (pulled in by `uvx` for the tests)
- `python3`

The parent tests skip, rather than fail, when an optional gate tool is
missing: `shellcheck`, `tmt` and `actionlint` each guard their own test.
Install all three to exercise the full suite locally; CI has them.

______________________________________________________________________

## Layout

- `copier.yaml`: the questionnaire and the Jinja environment options.
- `template/`: everything rendered into a generated repository. Files ending
  `.jinja` are rendered; the rest are copied verbatim. Path components may
  themselves be Jinja expressions, which is how per-target plans and the
  spec filename are produced.
- `tests/`: `pytest-copier` tests that render projects and assert properties
  of the output.
- `scripts/`: the shared en-GB-oxendict dictionary tooling.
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

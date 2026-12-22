# Agent Instructions

## Repository purpose

This repository is a Copier template for generating RPM packaging
repositories. It is not itself a packaging repository. Files under
`template/` are rendered into downstream projects; files under `tests/`
prove properties of that rendered output.

When changing generated behaviour, change the template and the parent test
that proves it. Prefer assertions against the generated project's public
commands — `make unit`, `tmt lint`, `shellcheck` — over assertions about the
internals of the scripts it ships.

## Gates

```sh
make test        # render projects and assert their properties
make lint        # ruff over the parent tests
make check-fmt   # ruff format --check
make typecheck   # mypy over the parent tests
make spelling    # en-GB-oxendict prose check
```

Run `make test` after changing `copier.yaml`, `template/` or `tests/`. Run
`make spelling` after changing Markdown or Markdown templates. Do not run
gates in parallel.

For long runs, capture output and review it before committing:

```bash
set -o pipefail
log=$(mktemp /tmp/rpm-test.XXXXXXXX) || exit 1
printf 'Test log: %s\n' "$log"
make test 2>&1 | tee "$log"
```

## Template conventions

- **Jinja comment delimiters are `[#` and `#]`**, set in `copier.yaml`.
  Shell and Python are full of `${#array[@]}`, which the default `{#` would
  swallow. Do not change this back.
- **GitHub Actions expressions need `{% raw %}`.** `${{ ... }}` is Jinja
  syntax. The workflow templates compute their Jinja values in a preamble,
  wrap the body in `raw`, and break out of it only where a value is
  interpolated.
- **The generated scripts must stay shellcheck-clean at style severity**,
  and the generated project's `make unit` must pass on a fresh render. Both
  are asserted by the parent tests.
- **Never mask a failure in generated code.** `|| true` around a command
  whose failure matters is a defect; `tests/test_build_contract.py` fails
  the build if one appears.
- **Never log the tarball URL.** It is overridable and may carry userinfo or
  a query token. This is likewise asserted.

## Validating by hand

Render into a temporary directory and run the generated project's own gates
from there:

```sh
copier copy --trust --defaults . /tmp/rendered
cd /tmp/rendered && make unit && tmt lint
```

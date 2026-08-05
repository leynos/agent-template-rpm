# agent-template-rpm

*A Copier template for repositories that package upstream software as RPMs.*

Generated repositories build an upstream release tarball inside a podman
container, publish the packages atomically, and exercise the result with
`tmt` plans in containers — the approach proven in
[bash-completions-rpm](https://github.com/leynos/bash-completions-rpm).

______________________________________________________________________

## Usage

```shell
copier copy gh:leynos/agent-template-rpm my-package-rpm
cd my-package-rpm
make unit     # host-side checks: no network, no container runtime
make checksum # fetch the tarball and print its sha256
make test     # build the RPMs and run the tmt plans
```

______________________________________________________________________

## What the generated repository gets

- **A spec** with `%build`/`%install` boilerplate for autotools, CMake or
  meson, optional `Epoch:` and `BuildArch: noarch`, and a starting
  changelog entry.
- **A build script** that pins the tarball by sha256, caches it under a
  checksum gate, resolves `BuildRequires:` with `dnf builddep`, and stages
  every build in a private directory.
- **Atomic publication.** Output is validated for completeness and then
  swapped into `dist/<target>/` in one step under a per-target lock, with a
  documented, recoverable fallback for hosts without `RENAME_EXCHANGE`.
- **Structured diagnostics.** Single-line `build_event key=value` records
  across the lifecycle, with the tarball URL — which may carry a token —
  never logged.
- **Host-side tests.** A fixed suite driven by FIFO handshakes rather than
  sleeps, plus a bounded state-space check of the build and cleanup machine.
  Neither needs a network or a container runtime.
- **`tmt` plans and tests** per target: smoke, upgrade-path and rpmlint.
- **CI and release workflows** with SHA-pinned actions, build diagnostics
  uploaded on failure, and a checksum manifest published with each release.

______________________________________________________________________

## Working on the template

```shell
make test        # render projects and assert their properties
make lint        # ruff over the parent tests
make check-fmt   # ruff format --check
make typecheck   # mypy over the parent tests
make spelling    # en-GB-oxendict prose check
```

See [the developer's guide](docs/developers-guide.md) for the layout and
conventions.

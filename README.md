# agent-template-rpm

*A Copier template for repositories that package upstream software as RPMs.*

Generated repositories build an upstream release tarball inside a podman
container, publish a complete package set, and exercise the result with
`tmt` plans in containers — the approach proven in
[bash-completions-rpm](https://github.com/leynos/bash-completions-rpm).

______________________________________________________________________

## Usage

```shell
copier copy gh:leynos/agent-template-rpm my-package-rpm
cd my-package-rpm
make unit     # host-side checks: no network, no container runtime
make checksum # fetch the tarball and print its sha256
# Set TARBALL_SHA256 in scripts/build-rpm.sh and finish the package spec.
make test     # build the RPMs and run the tmt plans
```

See the [user's guide](docs/users-guide.md) for what the questionnaire
controls, how to set the required checksum, and how to use the generated
repository.

______________________________________________________________________

## Generated repository

The generated project includes an RPM spec, checksum-gated build commands,
host-side checks, per-target `tmt` tests, and CI and release workflows. See the
[user's guide](docs/users-guide.md) for configuration and use, and the
[developer's guide](docs/developers-guide.md) for build, test and maintenance
details.

______________________________________________________________________

## Working on the template

```shell
make test        # render projects and assert their properties
make lint        # ruff, yamllint and actionlint
make check-fmt   # ruff format --check
make typecheck   # mypy over the parent tests
make spelling    # en-GB-oxendict prose check
```

See [the developer's guide](docs/developers-guide.md) for the layout and
conventions.

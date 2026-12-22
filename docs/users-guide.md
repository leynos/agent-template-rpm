# User's guide

This guide covers the Copier questionnaire and the first steps after generating
an RPM packaging repository.

## Generate a repository

Install Copier 9 or later and run the following commands.

```shell
copier copy gh:leynos/agent-template-rpm my-package-rpm
cd my-package-rpm
```

The questionnaire sets the project and RPM metadata, source archive details,
build system, package architecture and target distributions. Its answers
change the generated spec, scripts, plans, Makefile and workflow matrix.

## Questionnaire

### `project_name`

Human-readable project name.

### `package_name`

RPM name, spec filename and generated package paths.

### `package_summary`

Text in the RPM spec.

### `package_description`

Text in the RPM spec.

### `upstream_version`

Initial spec version, tarball name and test expectations.

### `upstream_url`

Project homepage in the spec.

### `source_url`

Upstream release archive URL used to calculate the checksum and as the build URL template. Keep the version literal so the build script can substitute its `VERSION`.

### `source_archive_extension`

Archive suffix used by `Source0`, the cache and build tests.

### `source_sha256`

Expected SHA-256. The default is empty, and a build refuses to run until it is filled in.

### `build_system`

`%build` and `%install` boilerplate for `autotools`, `cmake`, `meson` or `custom`. For `custom`, replace the starter commands with the upstream build and install steps.

### `is_noarch`

Adds `BuildArch: noarch` when enabled.

### `package_epoch`

Adds `Epoch:` when greater than zero. Leave it at zero unless the package must outrank a distribution package with a higher version. An epoch can only increase once published.

### `license_id`

SPDX licence identifier in the spec.

### `target_fedora`

Controls the Fedora target, release and container image.

### `fedora_release`

Controls the Fedora target, release and container image.

### `fedora_image`

Controls the Fedora target, release and container image.

### `target_rocky`

Controls the Rocky Linux target, release and container image.

### `rocky_release`

Controls the Rocky Linux target, release and container image.

### `rocky_image`

Controls the Rocky Linux target, release and container image.

### `maintainer_name`

Maintainer identity in the initial changelog entry.

### `maintainer_email`

Maintainer identity in the initial changelog entry.

### `changelog_date`

Date in the initial changelog entry.

The generated spec is a starting point. For a `custom` build system, replace
the example `%build` and `%install` commands. Add the package's actual build
dependencies to `BuildRequires:`. Replace the `%files` example with the files
the package installs, and adjust `%autosetup` if the archive does not unpack
to the directory layout expected by the spec. `rpmbuild` will fail until the
`%files` list matches the installed payload.

Disabling a distribution removes its plan, Makefile targets and CI matrix
entry. At least one target must remain enabled.

## Prepare and test the package

If the checksum is empty, calculate it in the generated repository.

```shell
make checksum
```

This downloads the configured release archive and prints its SHA-256. Set
`source_sha256` when answering Copier, or put the printed value in
`TARBALL_SHA256` in `scripts/build-rpm.sh` after generation. Verify the source
URL and checksum correspond to the same archive.

Run the host-side checks and the target build and test plans.

```shell
make unit
make test
```

`make unit` uses local fixtures and stubs, so it needs no network or container
runtime. `make test` builds RPMs in podman containers and runs the enabled
`tmt` plans. Install the generated RPMs using the examples in the generated
README and user's guide.

For developer workflow and details of the generated build system, see the
[developer's guide](developers-guide.md).

#!/bin/bash
# Build and validate a private set of RPMs before publication.
# scripts/build-rpm.sh sources this library for build_in_container and
# validate_staging. It supplies PODMAN, image, repo_root, spec_file, cache_file,
# tarball, STAGING_ROOT and target_name. The build sets staging_dir for
# validation, publication and the caller's cleanup trap.

# Build the spec against the cached tarball inside a throwaway container,
# writing the packages to a staging directory owned by this invocation. The
# published directory is deliberately not mounted: nothing outside this
# script ever sees a half-populated output directory.
build_in_container() {
    mkdir -p "${STAGING_ROOT}"
    staging_dir=$(mktemp -d "${STAGING_ROOT}/${target_name}.XXXXXX")
    log_event staging_created

    log_event container_build_start
    # The single-quoted script below is expanded by the container's shell,
    # not this one, so its ${...} references must survive unexpanded.
    # shellcheck disable=SC2016
    if ! "${PODMAN}" run --rm \
        -v "${repo_root}/${spec_file}:/work/${spec_file}:ro,z" \
        -v "${cache_file}:/work/${tarball}:ro,z" \
        -v "${staging_dir}:/out:z" \
        -e "SPEC_FILE=${spec_file}" \
        "${image}" \
        bash -c '
            set -euo pipefail
            dnf -y install rpm-build make "dnf-command(builddep)"
            dnf -y builddep "/work/${SPEC_FILE}"
            topdir=/work/rpmbuild
            mkdir -p "${topdir}/SOURCES"
            cp /work/*.tar.* "${topdir}/SOURCES/"
            rpmbuild --define "_topdir ${topdir}" -ba "/work/${SPEC_FILE}"
            mkdir -p /out/srpm
            find "${topdir}/RPMS" -name "*.rpm" -exec cp -t /out/ {} +
            cp "${topdir}"/SRPMS/*.src.rpm /out/srpm/
            ls -l /out /out/srpm
        '; then
        log_event container_build_failed
        die "the container build for ${target_name} failed; see the output above"
    fi
}

# Refuse to publish anything but a complete set. A build that produced only
# some of its packages must leave the previous output in place rather than
# replace it with something the tmt plans and the release job would then
# treat as the build's full result.
validate_staging() {
    local binaries srpms missing=()

    binaries=$(find "${staging_dir}" -maxdepth 1 -type f -name '*.rpm' | wc -l)
    srpms=0
    if [[ -d ${staging_dir}/srpm ]]; then
        srpms=$(find "${staging_dir}/srpm" -maxdepth 1 -type f \
            -name '*.src.rpm' | wc -l)
    fi

    [[ ${binaries} -ge 1 ]] || missing+=('at least one binary RPM')
    [[ ${srpms} -ge 1 ]] || missing+=('the source RPM')

    if [[ ${#missing[@]} -ne 0 ]]; then
        log_event validation_failed "binaries=${binaries}" "srpms=${srpms}" \
            "detail=missing ${missing[*]}"
        die "incomplete build for ${target_name}, missing: ${missing[*]}"
    fi
    log_event validation_ok "binaries=${binaries}" "srpms=${srpms}"
}

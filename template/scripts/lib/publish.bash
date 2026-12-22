#!/bin/bash
# Publish validated RPMs while preserving a recoverable previous set.
# scripts/build-rpm.sh sources this library for publish_staging, which
# locks the target and calls replace_output. Both share target_name,
# staging_dir and outdir_path. LOCK_DIR and FLOCK control locking, while
# PUBLISH_EXCHANGE and PUBLISH_MV control replacement and rollback.

# Replace the published directory with the staged one under an exclusive
# per-target lock.
#
# `mv -T --exchange` (renameat2 RENAME_EXCHANGE) swaps the two directories in
# one atomic step, so a reader of <outdir> sees either the whole previous set
# or the whole new one. Hosts without it — coreutils older than 9.5, or a
# filesystem that does not implement the call — take the fallback path, which
# is NOT atomic: it moves the previous output aside and then moves staging
# into place, so <outdir> is briefly absent during a normal swap. No partial
# or mixed set is ever visible either way.
#
# If the fallback's promotion fails, the previous output is rolled back into
# place and the build exits non-zero. If the rollback itself fails, the build
# still exits non-zero and the previous complete output is left at
# <staging>.previous, which per-build cleanup preserves.
# Recover it before make clean removes dist/ and cache contents (except
# the lock directory). Only staging outside both trees is safe from both.
publish_staging() {
    local published_fd publication_mode publication_error fallback_reason exchange_error
    mkdir -p "${LOCK_DIR}" "$(dirname "${outdir_path}")"
    exec {published_fd}>"${LOCK_DIR}/publish-${target_name}.lock"
    "${FLOCK}" -x "${published_fd}"
    log_event publication_lock_acquired

    replace_output
    exec {published_fd}>&-
    case $publication_mode in
        fallback) log_event published mode=fallback "fallback_reason=${fallback_reason}" ;;
        failed) die "$publication_error" ;;
        *) log_event published "mode=${publication_mode}" ;;
    esac
}

# Return the outcome to publish_staging via its dynamically scoped locals.
replace_output() {
    local previous
    publication_mode=failed
    if [[ ! -e ${outdir_path} ]]; then
        # First publication: a plain rename into a free name is atomic.
        if mv -T "${staging_dir}" "${outdir_path}"; then
            publication_mode=first
        else
            publication_error="could not publish ${target_name}"
        fi
        return
    fi

    if [[ ${PUBLISH_EXCHANGE} != never ]] &&
        exchange_error=$(mv -T --exchange "${staging_dir}" "${outdir_path}" 2>&1); then
        # staging_dir now holds the superseded set; cleanup drops it.
        publication_mode=exchange
        return
    fi

    if [[ ${PUBLISH_EXCHANGE} == never ]]; then
        fallback_reason=exchange_disabled
    else
        fallback_reason=exchange_failed
        log_event exchange_failed "detail=${exchange_error}"
    fi

    previous="${staging_dir}.previous"
    if ! mv -T "${outdir_path}" "${previous}"; then
        publication_error="could not move the previous output of ${target_name} aside"
        return
    fi

    if "${PUBLISH_MV}" -T "${staging_dir}" "${outdir_path}"; then
        rm -rf "${previous}"
        publication_mode=fallback
        return
    fi

    log_event publish_fallback_failed "fallback_reason=${fallback_reason}"
    log_event rollback_start "recoverable_path=${previous}"
    if "${PUBLISH_MV}" -T "${previous}" "${outdir_path}"; then
        log_event rollback_ok
        publication_error="publication of ${target_name} failed; the previous complete output has been restored"
        return
    fi

    log_event rollback_failed "recoverable_path=${previous}"
    publication_error="publication of ${target_name} failed and the rollback failed; the previous complete output is preserved at ${previous}"
}

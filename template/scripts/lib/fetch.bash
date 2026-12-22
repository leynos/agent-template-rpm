#!/bin/bash
# Populate the shared source cache with checksum-verified downloads.
# scripts/build-rpm.sh sources this library for checksum_matches and
# fetch_tarball. Both use tarball_sha256 and SHA256SUM. Fetching also uses
# CURL, tarball_url, tarball, cache_dir and cache_file, and records the
# partial file in download_tmp for the caller's cleanup trap.

# True when $1 exists and matches the expected checksum.
checksum_matches() {
    [[ -f $1 ]] || return 1
    echo "${tarball_sha256}  $1" | "${SHA256SUM}" -c --status -
}

# Fetch the upstream tarball into the shared cache, leaving a file at
# "${cache_file}" whose checksum matches ${tarball_sha256}.
#
# The cache is shared between targets and between concurrent runs: two make
# invocations, or two direct calls to this script, can reach here at once.
# Downloading to a per-invocation temporary file and publishing it with a
# single rename keeps that safe — concurrent runs cannot truncate each
# other's download or expose a partial file under the final name. Reuse is
# gated on the checksum rather than on mere presence, so a file left behind
# by an interrupted run is re-fetched instead of failing the build.
fetch_tarball() {
    [[ -n ${tarball_sha256} ]] ||
        die "no upstream checksum is set; run 'make checksum' and paste the value into TARBALL_SHA256"

    [[ ${tarball_sha256} =~ ^[[:xdigit:]]{64}$ ]] ||
        die "the upstream checksum must contain 64 hexadecimal digits"

    mkdir -p "${cache_dir}"

    if checksum_matches "${cache_file}"; then
        log_event cache_hit "tarball=${tarball}"
        return
    fi
    log_event cache_miss "tarball=${tarball}"

    # The URL is never logged: it is overridable and may carry userinfo or a
    # query token. The filename is enough to identify what is being fetched.
    log_event download_start "tarball=${tarball}"
    download_tmp=$(mktemp "${cache_dir}/${tarball}.XXXXXX")
    local curl_stderr
    if ! curl_stderr=$("${CURL}" -fsSL --connect-timeout 15 --max-time 300 --retry 2 -o "${download_tmp}" "${tarball_url}" 2>&1 >/dev/null); then
        die "download of ${tarball} failed: $(redact_secrets <<<"${curl_stderr}" | tr '\n' ' ')"
    fi
    if ! checksum_matches "${download_tmp}"; then
        log_event checksum_failed "tarball=${tarball}"
        die "checksum mismatch for downloaded ${tarball}"
    fi
    mv -f "${download_tmp}" "${cache_file}"
    download_tmp=
    log_event cache_published "tarball=${tarball}"
}

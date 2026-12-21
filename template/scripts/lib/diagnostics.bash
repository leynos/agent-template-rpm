#!/bin/bash
# Produce structured build events and redact sensitive download details.
# scripts/build-rpm.sh sources this library before the fetch, container and
# publication helpers use log_event, redact_secrets and die. elapsed_seconds
# reads BUILD_ELAPSED_SECONDS or Bash SECONDS. Events use target_name and
# build_id, initialized from BUILD_ID or the process ID and RANDOM.

# Keep time and identifier generation separate from event formatting.
elapsed_seconds() {
    printf '%s' "${BUILD_ELAPSED_SECONDS:-$SECONDS}"
}

# Only accept a single log-safe field from the caller.
build_id=${BUILD_ID:-}
if [[ ! ${build_id} =~ ^[a-zA-Z0-9._-]+$ ]]; then
    build_id="$$-${RANDOM}"
fi

# Encode every field centrally using shell-compatible quoting.
log_event() {
    local event=$1 field key value
    shift
    printf 'build_event'
    for field in "event=${event}" "target=${target_name}" "build_id=${build_id}" \
        "elapsed_seconds=$(elapsed_seconds)" "$@"; do
        key=${field%%=*}
        value=${field#*=}
        printf ' %s=%q' "${key}" "${value}"
    done
    printf '\n'
}

# Strip anything secret-bearing out of text captured from another command
# before it is logged: URL userinfo, and query strings.
redact_secrets() {
    sed -E -e 's#([a-zA-Z][a-zA-Z0-9+.-]*://)[^/[:space:]]*@#\1REDACTED@#g' \
        -e 's#\?[^[:space:]]*#?REDACTED#g'
}

die() {
    log_event build_failed "detail=$*"
    echo "$0: $*" >&2
    exit 1
}

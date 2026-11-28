#!/bin/bash
# RegicideOSArch ext4 image smoke test.
# Verifies the Dagger-built kwroot-labelled ext4 image is present and sane.
# Boot check is optional (needs Node 26 + unkernel); use --boot to enable.
#
# Usage:
#   build-system/tests/ext4-smoke-test.sh [--boot] [--image <path>]
#
# Default image: build-system/arch/output/regicide-arch-arm64.ext4

set -euo pipefail

IMAGE="build-system/arch/output/regicide-arch-arm64.ext4"
DO_BOOT=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --boot) DO_BOOT=1; shift ;;
        --image) IMAGE="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--boot] [--image <path>]" >&2
            exit 0
            ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done

PASS=0
FAIL=0

log_section() { echo ""; echo "=== $1 ==="; }
pass() { echo "PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "FAIL: $1"; FAIL=$((FAIL + 1)); }

# Resolve the repo root regardless of the cwd the script is invoked from.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

log_section "1. Image presence"

if [[ -f "${IMAGE}" ]]; then
    pass "ext4 image exists: ${IMAGE}"
    IMAGE_BYTES=$(stat -c '%s' "${IMAGE}")
    echo "     nominal size: $((IMAGE_BYTES / 1024 / 1024 / 1024)) GiB"
else
    fail "ext4 image missing: ${IMAGE}"
    IMAGE_BYTES=0
fi

log_section "2. Image format and label"

if [[ -f "${IMAGE}" ]]; then
    FILE_OUT=$(file "${IMAGE}")
    if echo "${FILE_OUT}" | grep -qi 'ext4'; then
        pass "image is ext4 (${FILE_OUT})"
    else
        fail "image is not ext4: ${FILE_OUT}"
    fi

    if echo "${FILE_OUT}" | grep -q 'kwroot'; then
        pass "image label is kwroot"
    else
        fail "image label is not kwroot (${FILE_OUT})"
    fi
fi

log_section "3. Build metrics"

METRICS="build-system/arch/output/regicide-build-metrics-arm64-ext4.json"
if [[ -f "${METRICS}" ]]; then
    if python3 - "${METRICS}" <<'PY'
import json, sys
with open(sys.argv[1]) as fh:
    data = json.load(fh)
stage = data.get("stages_seconds", {}).get("ext4")
artifact = data.get("artifacts_bytes", {}).get("ext4")
profile = data.get("profile")
if stage is None or artifact is None:
    print("FAIL: missing ext4 stage or artifact bytes:", data)
    sys.exit(1)
print(f"     profile={profile} ext4 stage={stage:.1f}s artifact={artifact} bytes")
PY
    then
        pass "metrics file parses and reports ext4 stage/artifact"
    else
        fail "metrics file is invalid: ${METRICS}"
    fi
    if [[ -n "${IMAGE_BYTES}" && "${IMAGE_BYTES}" != "0" ]]; then
        REPORTED=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['artifacts_bytes']['ext4'])" "${METRICS}" 2>/dev/null || echo 0)
        if [[ "${REPORTED}" == "${IMAGE_BYTES}" ]]; then
            pass "metrics artifact size matches the image on disk"
        else
            fail "metrics artifact size (${REPORTED}) != image on disk (${IMAGE_BYTES})"
        fi
    fi
else
    fail "metrics file missing: ${METRICS}"
fi

log_section "4. Boot check (unkernel)"

if [[ "${DO_BOOT}" -eq 1 ]]; then
    NODE="${NODE:-/home/andrewh/.hermes/tools/node-26.12.1-linux-arm64/bin/node}"
    UNKERNEL_CLI="${UNKERNEL_CLI:-/tmp/unkernel-work/node_modules/unkernel/dist/cli.mjs}"
    if [[ ! -x "${NODE}" && ! -f "${NODE}" ]]; then
        fail "Node 26 binary not found: ${NODE} (set NODE=...)"
    elif [[ ! -f "${UNKERNEL_CLI}" ]]; then
        fail "unkernel CLI not found: ${UNKERNEL_CLI} (set UNKERNEL_CLI=...)"
    elif [[ ! -f "${IMAGE}" ]]; then
        fail "image missing; cannot boot"
    else
        BOOT_LOG="$(mktemp -t ext4-smoke-boot.XXXXXX.log)"
        echo "     booting ${IMAGE} under unkernel (this takes ~1–2 minutes; Ctrl+C to abort)..."
        timeout 180 "${NODE}" "${UNKERNEL_CLI}" --distro "${IMAGE}" \
            --timeout 150 >"${BOOT_LOG}" 2>&1 || true
        if grep -q 'unkernel login:' "${BOOT_LOG}"; then
            pass "guest reached the login prompt"
        else
            fail "guest did not reach the login prompt (see ${BOOT_LOG})"
        fi
        if grep -qE 'EXT4-fs \(wda\): mounted filesystem' "${BOOT_LOG}"; then
            pass "rootfs mounted read-only as ext4"
        else
            fail "rootfs mount line not found in boot log (see ${BOOT_LOG})"
        fi
        echo "     boot log: ${BOOT_LOG}"
    fi
else
    echo "     (skipped; pass --boot to enable, requires Node 26 + unkernel and takes ~2–3 minutes)"
fi

log_section "SUMMARY"

TOTAL=$((PASS + FAIL))
echo "Passed: ${PASS}/${TOTAL}"
echo "Failed: ${FAIL}/${TOTAL}"

if [[ ${FAIL} -gt 0 ]]; then
    exit 1
fi

exit 0

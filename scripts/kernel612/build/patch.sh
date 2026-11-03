#!/bin/bash
#================================================================
#  patch.sh - Linux 6.12 hi3798mv200 patch management
#
#  Usage:
#    ./scripts/kernel612/build/patch.sh status   # diff stat vs v6.12
#    ./scripts/kernel612/build/patch.sh gen      # export patches to patches/6.12/
#    ./scripts/kernel612/build/patch.sh apply    # apply patches onto clean v6.12
#    ./scripts/kernel612/build/patch.sh reset    # discard uncommitted kernel changes
#
#  Kernel work tree: source/kernel/linux-6.12.y
#  Kernel branch   : hi3798mv200-6.12 (based on tag v6.12)
#================================================================
set -e

SDK_DIR="$(cd "$(dirname "$0")/../../.." && pwd)"
KERNEL_DIR="${SDK_DIR}/source/kernel/linux-6.12.y"
PATCH_DIR="${SDK_DIR}/patches/6.12"
BASE_TAG="v6.12"
BRANCH="hi3798mv200-6.12"

die() {
    echo "ERROR: $*" >&2
    exit 1
}

check_env() {
    [ -d "${KERNEL_DIR}/.git" ] || die "kernel repo not found: ${KERNEL_DIR}" \
        "run: git clone --depth 1 --branch v6.12 https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git ${KERNEL_DIR}"
}

cmd_status() {
    check_env
    echo "=== branch: $(git -C "${KERNEL_DIR}" rev-parse --abbrev-ref HEAD) ==="
    echo "=== diff stat vs ${BASE_TAG} ==="
    git -C "${KERNEL_DIR}" diff --stat "${BASE_TAG}" HEAD
    echo "=== uncommitted changes ==="
    git -C "${KERNEL_DIR}" status --short
}

cmd_gen() {
    check_env
    mkdir -p "${PATCH_DIR}"
    rm -f "${PATCH_DIR}"/*.patch
    local range="${BASE_TAG}..${BRANCH}"
    if ! git -C "${KERNEL_DIR}" rev-parse --verify "${BRANCH}" >/dev/null 2>&1; then
        range="${BASE_TAG}"
        echo "WARN: branch ${BRANCH} not found, exporting working tree diff instead"
        git -C "${KERNEL_DIR}" diff "${BASE_TAG}" > "${PATCH_DIR}/0000-working-tree.patch"
        echo "generated: $(ls -1 "${PATCH_DIR}")"
        return
    fi
    git -C "${KERNEL_DIR}" format-patch "${range}" -o "${PATCH_DIR}"
    echo "generated into ${PATCH_DIR}:"
    ls -1 "${PATCH_DIR}"/*.patch 2>/dev/null || echo "  (no patches - kernel tree identical to ${BASE_TAG})"
}

cmd_apply() {
    check_env
    [ -d "${PATCH_DIR}" ] || die "no patch directory: ${PATCH_DIR}"
    local patches=("${PATCH_DIR}"/*.patch)
    if [ ! -e "${patches[0]}" ]; then
        echo "no patches to apply"
        return
    fi
    echo "checkout ${BASE_TAG} -> create branch ${BRANCH}"
    git -C "${KERNEL_DIR}" checkout -f "${BASE_TAG}" 2>/dev/null || \
        git -C "${KERNEL_DIR}" checkout -f "${BASE_TAG}"
    git -C "${KERNEL_DIR}" checkout -B "${BRANCH}"
    for p in "${patches[@]}"; do
        echo "applying $(basename "${p}")"
        git -C "${KERNEL_DIR}" am "${p}"
    done
    echo "all patches applied on branch ${BRANCH}"
}

cmd_reset() {
    check_env
    git -C "${KERNEL_DIR}" reset --hard "${BRANCH}"
    git -C "${KERNEL_DIR}" clean -fd
    echo "kernel tree reset to ${BRANCH}"
}

case "${1:-}" in
    status) cmd_status ;;
    gen)    cmd_gen ;;
    apply)  cmd_apply ;;
    reset)  cmd_reset ;;
    *)
        echo "Usage: $0 {status|gen|apply|reset}"
        echo "  status - show kernel changes vs ${BASE_TAG}"
        echo "  gen    - export kernel commits to ${PATCH_DIR}"
        echo "  apply  - apply exported patches onto clean ${BASE_TAG}"
        echo "  reset  - discard uncommitted kernel changes"
        exit 1
        ;;
esac

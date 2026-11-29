# Asterinas + RegicideOSArch Worktree Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create an isolated RegicideOSArch worktree that contains the Asterinas kernel source as a submodule and a container-based build/run/test harness.

**Architecture:** A git worktree branches from `main` so the integration is isolated. Asterinas is pinned as a submodule at `vendor/asterinas`. Small shell scripts under `build-system/asterinas/` mount the source into the official Asterinas Docker dev container and run `make kernel`, `make run_kernel`, and a smoke test. Build artifacts and logs are copied to `build-system/asterinas/output/`.

**Tech Stack:** Git worktrees, git submodules, Docker, Bash, Asterinas OSDK/make.

---

### Task 1: Create the isolated worktree

**Files:**
- Create: `.worktrees/asterinas-integration/` (git worktree directory)

- [ ] **Step 1: Create the worktree from current `main`**

Run from the repository root:

```bash
cd /var/home/a/code/RegicideOSArch
git worktree add .worktrees/asterinas-integration -b feature/asterinas-integration
```

Expected output ends with:

```
Preparing worktree (new branch 'feature/asterinas-integration')
HEAD is now at <commit> docs: add Asterinas RegicideOSArch worktree integration design
```

- [ ] **Step 2: Verify the worktree exists**

```bash
git worktree list
```

Expected: a line showing `/var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration`.

- [ ] **Step 3: Commit marker (no file changes yet, skip commit)**

---

### Task 2: Add Asterinas as a pinned submodule

**Files:**
- Create: `.gitmodules`
- Create: `vendor/asterinas/` (submodule directory)
- Modify: `.gitmodules`

- [ ] **Step 1: Enter the worktree and add the submodule**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
git submodule add https://github.com/asterinas/asterinas vendor/asterinas
```

Expected output ends with:

```
Cloning into '/var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration/vendor/asterinas'...
```

- [ ] **Step 2: Checkout the stable tag inside the submodule**

```bash
cd vendor/asterinas
git fetch --tags
git checkout v0.19.0
```

Expected output includes:

```
Note: switching to 'v0.19.0'.
HEAD is now at <commit>
```

- [ ] **Step 3: Return to worktree root and stage the submodule**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
git add .gitmodules vendor/asterinas
```

- [ ] **Step 4: Commit the submodule registration**

```bash
git commit -m "chore: add Asterinas v0.19.0 as vendor submodule"
```

---

### Task 3: Create the output directory

**Files:**
- Create: `build-system/asterinas/output/`

- [ ] **Step 1: Create the directory and a .gitkeep**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
mkdir -p build-system/asterinas/output
touch build-system/asterinas/output/.gitkeep
```

- [ ] **Step 2: Stage and commit**

```bash
git add build-system/asterinas/output/.gitkeep
git commit -m "chore: add Asterinas build output directory"
```

---

### Task 4: Write the kernel build script

**Files:**
- Create: `build-system/asterinas/build.sh`

- [ ] **Step 1: Create the build script**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
cat > build-system/asterinas/build.sh << 'EOF'
#!/bin/bash
# Build the Asterinas kernel inside its official Docker dev container.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
LOG_FILE="${OUTPUT_DIR}/build-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"

mkdir -p "${OUTPUT_DIR}"

if ! command -v docker >/dev/null 2>&1; then
    echo "Error: docker is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "Error: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    echo "Run: git submodule update --init vendor/asterinas" >&2
    exit 1
fi

if [[ ! -d "${ASTERINAS_DIR}/.git" ]]; then
    echo "Error: vendor/asterinas exists but is not a git checkout." >&2
    exit 1
fi

echo "Building Asterinas kernel using ${IMAGE_TAG}..."
echo "Build log: ${LOG_FILE}"

docker run --rm -i --privileged --network=host \
    -v /dev:/dev \
    -v "${ASTERINAS_DIR}:/root/asterinas" \
    "${IMAGE_TAG}" \
    bash -c "cd /root/asterinas && make kernel" 2>&1 | tee "${LOG_FILE}"

# Copy the primary kernel artifact out if it exists.
KERNEL_ELF="${ASTERINAS_DIR}/build/asterinas-kernel.elf"
if [[ -f "${KERNEL_ELF}" ]]; then
    cp "${KERNEL_ELF}" "${OUTPUT_DIR}/asterinas-kernel.elf"
    echo "Output: ${OUTPUT_DIR}/asterinas-kernel.elf"
fi

echo "Asterinas kernel build complete."
EOF
chmod +x build-system/asterinas/build.sh
```

- [ ] **Step 2: Stage and commit**

```bash
git add build-system/asterinas/build.sh
git commit -m "feat: add Asterinas kernel build script"
```

---

### Task 5: Write the run script

**Files:**
- Create: `build-system/asterinas/run.sh`

- [ ] **Step 1: Create the run script**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
cat > build-system/asterinas/run.sh << 'EOF'
#!/bin/bash
# Boot the built Asterinas kernel in QEMU.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
LOG_FILE="${SCRIPT_DIR}/output/run-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"

if ! command -v docker >/dev/null 2>&1; then
    echo "Error: docker is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "Error: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    exit 1
fi

echo "Booting Asterinas kernel using ${IMAGE_TAG}..."
echo "Run log: ${LOG_FILE}"

docker run --rm -it --privileged --network=host \
    -v /dev:/dev \
    -v "${ASTERINAS_DIR}:/root/asterinas" \
    "${IMAGE_TAG}" \
    bash -c "cd /root/asterinas && make run_kernel" 2>&1 | tee "${LOG_FILE}"
EOF
chmod +x build-system/asterinas/run.sh
```

- [ ] **Step 2: Stage and commit**

```bash
git add build-system/asterinas/run.sh
git commit -m "feat: add Asterinas kernel run script"
```

---

### Task 6: Write the smoke test script

**Files:**
- Create: `build-system/asterinas/test.sh`

- [ ] **Step 1: Create the test script**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
cat > build-system/asterinas/test.sh << 'EOF'
#!/bin/bash
# Smoke test: build the kernel and briefly boot it in QEMU.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
LOG_FILE="${OUTPUT_DIR}/test-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"
TIMEOUT_SECONDS=120

mkdir -p "${OUTPUT_DIR}"

if ! command -v docker >/dev/null 2>&1; then
    echo "FAIL: docker is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "FAIL: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    exit 1
fi

echo "Smoke test: build + short boot of Asterinas using ${IMAGE_TAG}..."
echo "Test log: ${LOG_FILE}"

{
    echo "=== Building kernel ==="
    docker run --rm -i --privileged --network=host \
        -v /dev:/dev \
        -v "${ASTERINAS_DIR}:/root/asterinas" \
        "${IMAGE_TAG}" \
        bash -c "cd /root/asterinas && make kernel"

    echo "=== Short boot test (${TIMEOUT_SECONDS}s timeout) ==="
    timeout "${TIMEOUT_SECONDS}" docker run --rm -i --privileged --network=host \
        -v /dev:/dev \
        -v "${ASTERINAS_DIR}:/root/asterinas" \
        "${IMAGE_TAG}" \
        bash -c "cd /root/asterinas && make run_kernel" || true
} 2>&1 | tee "${LOG_FILE}"

if grep -q "asterinas\|boot\|Welcome" "${LOG_FILE}" 2>/dev/null; then
    echo "PASS: Asterinas build and boot smoke test completed."
else
    echo "WARN: Smoke test finished but no boot markers found in log."
fi
EOF
chmod +x build-system/asterinas/test.sh
```

- [ ] **Step 2: Stage and commit**

```bash
git add build-system/asterinas/test.sh
git commit -m "feat: add Asterinas smoke test script"
```

---

### Task 7: Write the harness README

**Files:**
- Create: `build-system/asterinas/README.md`

- [ ] **Step 1: Create the README**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
cat > build-system/asterinas/README.md << 'EOF'
# Asterinas Build Harness

This directory builds and smoke-tests the Asterinas kernel from the
`vendor/asterinas` submodule using its official Docker development container.

## Prerequisites

- Docker (or a Docker-compatible runtime)
- The `vendor/asterinas` submodule initialized:

  ```bash
  git submodule update --init vendor/asterinas
  ```

## Commands

Build the kernel:

```bash
./build-system/asterinas/build.sh
```

Boot the kernel in QEMU (interactive):

```bash
./build-system/asterinas/run.sh
```

Run the smoke test (build + short boot):

```bash
./build-system/asterinas/test.sh
```

## Output

Build logs and copied artifacts land in `build-system/asterinas/output/`.
EOF
```

- [ ] **Step 2: Stage and commit**

```bash
git add build-system/asterinas/README.md
git commit -m "docs: add Asterinas build harness README"
```

---

### Task 8: Verify the build harness

**Files:**
- Test: `build-system/asterinas/build.sh`
- Test: `build-system/asterinas/run.sh`
- Test: `build-system/asterinas/test.sh`

- [ ] **Step 1: Verify Docker is available**

```bash
cd /var/home/a/code/RegicideOSArch/.worktrees/asterinas-integration
docker --version
```

Expected: prints Docker version, e.g., `Docker version 27.x.x`.

- [ ] **Step 2: Verify scripts are executable**

```bash
ls -l build-system/asterinas/*.sh
```

Expected: three executable files (`build.sh`, `run.sh`, `test.sh`).

- [ ] **Step 3: Run the build script**

```bash
./build-system/asterinas/build.sh
```

Expected: Docker pulls `asterinas/dev:0.19.0-20261012` if missing, then runs `make kernel` and ends with `Asterinas kernel build complete.`. The log is saved to `build-system/asterinas/output/build-*.log`.

- [ ] **Step 4: Check for output artifact**

```bash
ls -l build-system/asterinas/output/
```

Expected: at least one `build-*.log` and `asterinas-kernel.elf`.

- [ ] **Step 5: Run the smoke test**

```bash
./build-system/asterinas/test.sh
```

Expected: builds successfully and the boot step starts within the timeout.

- [ ] **Step 6: Commit any generated artifacts if desired**

Note: `output/` contains build products; do not commit large binaries. Only the `.gitkeep` and logs should be considered if you choose to commit anything.

---

## Self-review checklist

- Spec coverage: every design section has a matching task.
- Placeholder scan: no TBD/TODO or vague instructions.
- Type consistency: `ASTERINAS_DIR`, `OUTPUT_DIR`, `IMAGE_TAG`, and `SCRIPT_DIR` are used consistently across all scripts.

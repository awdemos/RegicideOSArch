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

Run the in-kernel test suite (builds and boots a test image per crate group):

```bash
./build-system/asterinas/test-kernel.sh
```

The default timeout for the kernel test suite is 30 minutes. Override it with:

```bash
ASTERINAS_KTEST_TIMEOUT=1200 ./build-system/asterinas/test-kernel.sh
```

## How it works

`common.sh` holds shared configuration and helpers used by the three scripts:

- Docker device/volume flags (`/dev/kvm` when present, privileged mode)
- Rust/cargo cache directories under `build-system/asterinas/.cache/`
- Ownership restoration so root-owned container files do not block local work
- Idempotent application and automatic reversion of the compatibility patch

## Compatibility patch

The harness applies a small patch (`unwinding-pin.patch`) before building and
reverts it after the container exits. Asterinas v0.19.0's workspace specifies
`unwinding = "0.2.10"`, but OSDK's generated base crate treats that as a semver
range and resolves to `unwinding 0.2.11`, which requires a Rust nightly newer
than the one shipped in the official `asterinas/dev:0.19.0-20261012` container.
The patch pins `unwinding` to exactly `0.2.10` so the kernel builds with the
container's default toolchain.

Because the patch is reverted on exit, `vendor/asterinas` stays clean after a
normal run. If a run is interrupted hard (for example by `kill -9`), you can
restore the submodule manually:

```bash
git -C vendor/asterinas checkout -- Cargo.toml Cargo.lock
```

The scripts also set `OSDK_LOCAL_DEV=1` so OSDK uses the local submodule sources
instead of fetching `ostd` and related crates from crates.io.

## Output

Build logs and copied artifacts land in `build-system/asterinas/output/`.

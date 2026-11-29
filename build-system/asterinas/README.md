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

## Compatibility patch

The harness applies a small patch (`unwinding-pin.patch`) inside the container before building. Asterinas v0.19.0's workspace specifies `unwinding = "0.2.10"`, but OSDK's generated base crate treats that as a semver range and resolves to `unwinding 0.2.11`, which requires a Rust nightly newer than the one shipped in the official `asterinas/dev:0.19.0-20261012` container. The patch pins `unwinding` to exactly `0.2.10` so the kernel builds with the container's default toolchain.

The scripts also set `OSDK_LOCAL_DEV=1` so OSDK uses the local submodule sources instead of fetching `ostd` and related crates from crates.io.

## Output

Build logs and copied artifacts land in `build-system/asterinas/output/`.

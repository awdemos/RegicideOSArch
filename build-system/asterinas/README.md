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

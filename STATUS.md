# Arch Source Certification Status

Date: 2026-11-22

Source under test: `b11be0f8defe91bd55c90827666497a1cf2bdd15` plus documentation-only changes.

## Outcome

Source certification passed. End-to-end build certification is blocked because the container API is unavailable. This is not an artifact, disposable-VM, or bare-metal certification.

## Runtime and build gate

Installed tools were checked directly:

- Docker CLI: `Docker version 29.10.0, build fdd4b8e5da`.
- Podman CLI: `podman version 5.8.9`.
- Dagger CLI: `v1.0.0-beta.28`, commit `856a3dac`.
- ARM64 QEMU: `QEMU emulator version 11.1.3`.
- x86_64 QEMU: unavailable. `qemu-system-x86_64 --version` exited 127 with `/home/a/.local/bin/qemu-system-x86_64.real: error while loading shared libraries: libigvm.so.0.4: cannot open shared object file: No such file or directory`.

`docker info` exited 1. Its server error was:

```text
failed to connect to the docker API at unix:///var/run/docker.sock; check if the path is correct and if the daemon is running: dial unix /var/run/docker.sock: connect: no such file or directory
```

`podman info` exited 125 with:

```text
Error: fatal error, invalid internal status, unable to create a new pause process: cannot re-exec process to join the existing user namespace. Try running "podman system migrate" and if that doesn't work reboot to recover
```

`dagger query` exited 1 with:

```text
Dagger could not start the local engine using docker.

Make sure the runtime is running and your user can access it.
Run `docker version` to diagnose the problem.
To select another engine, see `dagger help engine`.
```

The documented command was not run because its required API could not be reached:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme --iso
```

## Source gate evidence

- `uv run --extra dev python -m pytest`: 159 collected, 157 passed, 2 skipped in 3.76 seconds.
- `uv run --extra dev python -m pytest -rs`: repeated the suite with 157 passed and 2 skipped in 3.71 seconds, and confirmed both skip reasons.
- Allowed environment-only skips: `tests/test_ab_root_integration.py:51` and `tests/test_integration.py:83`, both `Requires root for loop device mounts`.
- The combined suite includes the updater tests and 33 performance tests. The non-performance tests contributed 124 passes and the two environment-only skips.
- `python -m py_compile build-system/performance.py build-system/dagger_common.py build-system/dagger_pipeline.py build-system/dagger_pipeline_arm64.py build-system/dagger_pipeline_wsl.py`: passed for all five files.
- `python -m compileall src tests build-system`: passed.
- Changed shell files: 0. `bash -n` and ShellCheck were therefore not applicable.
- `git diff --check`: passed.

## Performance Task 6 and certification gaps

No measured performance or artifact result is claimed:

- The x86_64 extreme ISO build did not start, so no new metrics or artifacts were produced.
- The same-source default comparison did not run. SquashFS wall-time reduction and the at-least-50-percent target are unmeasured.
- The separate WSL and ARM64 builds did not run because the common Dagger prerequisite failed.
- Artifact structure, metrics payloads, hashes, and QCOW2 partition tables were not validated.
- No disposable VM boot, update, or rollback test ran. x86_64 QEMU has the additional shared-library blocker above.
- Bare-metal installation and update behavior remain uncertified.

No stale artifacts or host block devices were used. No real installation, privilege escalation, or push was performed.

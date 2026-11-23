# Arch Source Certification Status

Date: 2026-11-22

Source under test: `HEAD`, the resulting `fix: block hardlink symlink pivots` commit. This symbolic identifier always names the actual resulting commit; use `git rev-parse HEAD` for its full SHA.

## Outcome

Python source checks are green. Final security review is pending, so source certification is not yet claimed. End-to-end build certification is blocked because the container API is unavailable. This is not an artifact, disposable-VM, or bare-metal certification.

## Optional AI workforce asset fix

A user-reported separate Arch build reached the post-install stage but failed in `build-system/arch/post-install.d/56-ai-workforce.sh`: the isolated source did not contain the untracked AI workforce assets, so `cp -r /src/ai-workforce/src` failed after `pacman` had already run.

- The script now checks for `ai-workforce/src` and `ai-workforce/pyproject.toml` immediately after computing `REPO_ROOT`, before `pacman` or any filesystem modification. If either is absent, it prints a clear optional-assets skip message and exits 0. Complete asset sets retain the existing install behavior.
- A hermetic regression test runs the real script against an empty temporary `SRC_DIR` with failing sentinel package and filesystem executables. It verifies exit 0, the skip message, no system or package operations, and the static ordering of the guard before `pacman`.
- The separate build reached post-install, but a fresh successful rebuild has not yet been verified. All infrastructure blockers below remain unchanged, and no new build or runtime certification is claimed.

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

- `uv run --extra dev python -m pytest -rs`: 176 collected, 174 passed, 2 skipped in 3.74 seconds.
- Allowed environment-only skips: `tests/test_ab_root_integration.py:51` and `tests/test_integration.py:83`, both `Requires root for loop device mounts`.
- The combined suite includes the updater tests and 33 performance tests. The non-performance tests contributed 141 passes and the two environment-only skips.
- `uv run --extra dev python -m pytest tests/test_image.py -v`: 56 tests and 49 subtests passed in 3.15 seconds.
- `uv run --extra dev python -m compileall src tests build-system`: passed.
- `bash -n` and ShellCheck passed for `build-system/arch/post-install.d/56-ai-workforce.sh`. This security fix changes no shell files.
- `git diff --check`: passed.

## Archive-aware hardlink pivot security fix

- Prevalidation and runtime extraction filtering reject every hardlink whose raw target contains a `..` path component before absolute-target handling or lexical normalization. They then reject normalized targets that are archive symlinks or descend through archive-symlink parents. If the target is absent from the archive, old-root target and parent symlinks are rejected. Archive-supplied regular-file replacement remains allowed.
- Real archive regressions cover the pivot, hardlink, and duplicate regular-file payload exploit in both meaningful orders, nested target-parent pivots, and old-root target and parent symlinks. They assert external inode bytes and metadata, original destination entries, root metadata, and temporary-container cleanup remain unchanged.
- Raw-parent regressions cover `pivot/../victim`, `dir/pivot/../../victim`, normalized and absolute variants, and both member orders. All 12 subtests assert external inode identity, bytes, link count, ctime where available, mode, timestamps, and destination entries remain unchanged. Before the raw-parent guard, every pivot-first variant completed without rejection and every pivot-last variant raised unmanaged `KeyError`. After the guard, the focused raw-parent and compatibility selection passed 5 tests and 16 subtests.
- Compatibility regressions preserve valid relative and absolute hardlinks, absolute symlink chains in either order, and archive regular-file replacement of an old-root symlink target for both symlink and hardlink entries. Absolute-link normalization, escape rejection, and duplicate-path defenses remain covered.
- Before the archive-aware fix, the six focused tests reported five failed subtests: both pivot-last cases raised unmanaged `KeyError`, the target-first absolute symlink chain was rejected, and both old-root replacement cases raised `LinkOutsideDestinationError`. After that fix, the same focused selection passed 6 tests and 10 subtests.
- Final security review of this fix remains pending.

## Duplicate archive symlink security fix

- Prevalidation normalizes every member name with `PurePosixPath`, rejects paths shared by a symlink and any other member type in either order, and rejects duplicate symlink entries. Duplicate non-link members retain normal tar replacement semantics.
- Real archive regressions cover absolute and relative symlink/file collisions in both orders, trailing-slash and `./` variants, and duplicate symlinks with different targets. They verify external target bytes and destination originals remain unchanged and internal containers are cleaned.
- Before the fix, all seven exploit cases incorrectly completed installation. After the fix, the focused duplicate tests passed with 3 tests and 6 subtests, and the image suite passed with 49 tests and 27 subtests.
- Final security review of this fix remains pending.

## Final image-link compatibility fix

- Absolute symlink and hardlink targets are now validated relative to the image destination rather than the host root. Relative symlink and hardlink target semantics are unchanged.
- Member-path containment resolves the destination parent without following the final member itself. Direct upgrades can therefore replace an existing `opt -> /usr/opt` while parent symlink pivots and link-target escapes remain rejected.
- Real archive regressions prove that `opt -> /usr/opt` installs with its link text preserved, absolute hardlinks remain hardlinks, nested relative symlinks remain usable, and absolute-target escapes are rejected. A populated-old-root upgrade also verifies real `usr/opt` replacement, old payload removal, and staging and backup cleanup without extraction through the old final symlink.
- Existing traversal, internal-container, archive-symlink, destination-symlink, rollback, and special-file rejection coverage remains green.
- The focused image suite passed with 46 tests and 21 subtests. Before the fixes, the absolute symlink and hardlink tests failed with `LinkOutsideDestinationError`, and the populated-old-root upgrade failed with `OutsideDestinationError`; the escape and relative-link controls passed.

## Performance Task 6 and certification gaps

No measured performance or artifact result is claimed:

- The x86_64 extreme ISO build did not start, so no new metrics or artifacts were produced.
- The same-source default comparison did not run. SquashFS wall-time reduction and the at-least-50-percent target are unmeasured.
- The separate WSL and ARM64 builds did not run because the common Dagger prerequisite failed.
- Artifact structure, metrics payloads, hashes, and QCOW2 partition tables were not validated.
- No disposable VM boot, update, or rollback test ran. x86_64 QEMU has the additional shared-library blocker above.
- Bare-metal installation and update behavior remain uncertified.

No stale artifacts or host block devices were used. No real installation, privilege escalation, or push was performed.

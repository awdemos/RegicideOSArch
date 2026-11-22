# RegicideOSArch Production Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Match RegicideOS image verification, atomic download, and safe transactional extraction behavior while preserving Arch-specific update and boot logic.

**Architecture:** Port the reviewed updater security boundary from RegicideOS, adapting only Arch names and existing test fixtures. Keep pacman and A/B modules unchanged unless a regression demonstrates an independent defect.

**Tech Stack:** Python 3.12+, pytest, urllib, tarfile, Btrfs, Dagger, QEMU.

---

### Task 1: Reproducible Tests and Required Image Verification

**Files:** `pyproject.toml`, `uv.lock`, `src/regicide_update/cli_image.py`, `src/regicide_update/image.py`, `tests/test_cli_image.py`

- [ ] **Step 1: Declare dependencies and write failing CLI tests**

Add:

```toml
[project.optional-dependencies]
dev = [
    "pytest>=8",
    "dagger-io>=0.19",
    "toml>=0.10",
]
```

Run `uv sync --extra dev` and confirm the 79-test green baseline. Add tests proving install without verification aborts before `install_tarball` or `install_and_sync`; `--checksum ""` also aborts; `--allow-unverified` alone warns and proceeds; direct and A/B paths verify before installation.

- [ ] **Step 2: Run the tests and confirm red**

Run `uv run --extra dev python -m pytest tests/test_cli_image.py -v`. Expected: missing options are accepted and override options are unrecognized.

- [ ] **Step 3: Implement verification and private staging**

Add a mutually exclusive required group containing `--checksum` and `--allow-unverified`. Use `args.checksum is not None` so an empty checksum cannot select the override. Add `verify_sha256` and `_staged_image` to `image.py`, using `tempfile.TemporaryDirectory(prefix="regicide-image-", dir="/var/tmp")`, mode 0700, `shutil.copyfile`, and mode 0600. In `cmd_install`, wrap both direct and A/B operations:

```python
    with image._staged_image(path) as staged:
        if args.checksum is not None:
            image.verify_sha256(staged, args.checksum)
        elif args.allow_unverified:
            rc.warn("Installing an UNVERIFIED image via explicit development override.")
        else:
            rc.die("Image verification is required")
        if args.ab:
            from regicide_update import boot_entry
            slot = boot_entry.install_and_sync(staged)
            rc.info(f"A/B root update staged in slot {slot}; reboot to boot into it.")
        else:
            image.install_tarball(staged, str(roots_mount), args.reseed)
```

Add original-mutation regressions proving direct and A/B consume verified staged bytes after the original changes, and verify staging cleanup.

- [ ] **Step 4: Run focused and complete tests**

Run focused CLI tests and the full suite. Expected all green.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock src/regicide_update/cli_image.py src/regicide_update/image.py tests/test_cli_image.py
git commit -m "fix: require verified staged Arch images"
```

### Task 2: Atomic Complete Downloads and Strict Digests

**Files:** `src/regicide_update/image.py`, `tests/test_image.py`

- [ ] **Step 1: Write failing download and digest tests**

Add tests for interrupted reads, truncated Content-Length, malformed lengths, failed replace, cleanup failure, previous-cache preservation, temporary cleanup, malformed local digest, and malformed checksum-file digest. Replace urlretrieve mocks with urlopen response fixtures or real loopback HTTP servers.

- [ ] **Step 2: Confirm current failures**

Run `uv run --extra dev python -m pytest tests/test_image.py -v`. Expected unsupported urlretrieve keyword behavior and direct destination writes fail the new contract.

- [ ] **Step 3: Implement streamed atomic downloads**

Port the reviewed RegicideOS `_download`: parse optional Content-Length exactly, stream 1 MiB chunks into `NamedTemporaryFile` in the destination directory, count bytes, require exact declared length, flush/fsync, then `os.replace`. Manage parent creation, URLError, TimeoutError, OSError, HTTPException, and ValueError. On cleanup failure include both original and cleanup errors. Do not modify global socket timeout state.

Use strict 64-hex validation in both `verify_sha256` and selected `verify_checksum` values. Normalize case and surrounding whitespace.

- [ ] **Step 4: Run focused and complete tests**

Expected all download/digest and existing tests pass.

- [ ] **Step 5: Commit**

```bash
git add src/regicide_update/image.py tests/test_image.py
git commit -m "fix: make Arch image downloads atomic and verified"
```

### Task 3: Safe Transactional Archive Extraction

**Files:** `pyproject.toml`, `uv.lock`, `src/regicide_update/image.py`, `tests/test_image.py`, `tests/test_root_ab.py`

- [ ] **Step 1: Write failing archive security and metadata tests**

Cover parent components, absolute names, symlink and hardlink escapes, archive and existing-destination symlink pivots, FIFOs/devices, setuid and sticky mode preservation, numeric ownership, late-rejection destination preservation, same-subvolume rename containment, rollback, incomplete-rollback recovery retention, root metadata, and staging cleanup. Update root A/B fixtures to real xz archives with 0755 directory members.

- [ ] **Step 2: Confirm direct system-tar extraction fails the new tests**

Run focused tests and clean any artifact created by the old behavior.

- [ ] **Step 3: Implement the reviewed Arch-safe extraction boundary**

Set `requires-python = ">=3.12"` and regenerate uv.lock. Port RegicideOS `image.py` archive helpers and handoff behavior. Prevalidate all members and links; allow only regular files, directories, symlinks, and hardlinks. Use a containment-only runtime filter and `numeric_owner=True`. Extract to unique hidden staging inside canonical roots_path. Move existing entries into an internal backup, move staged entries with same-subvolume `os.rename`, restore original destination-root mode/UID/GID/timestamps, and roll back on failure. Retain backup data and report its path if rollback is incomplete. Never rename across roots_path.parent, which can cross a Btrfs subvolume boundary.

- [ ] **Step 4: Run focused and complete tests**

Expected all archive, updater, and A/B tests pass with no escaped or temporary artifacts.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock src/regicide_update/image.py tests/test_image.py tests/test_root_ab.py
git commit -m "fix: extract Arch images without path escapes or data loss"
```

### Task 4: Complete the Existing Extreme-Performance Plan

**Files:** those listed in `docs/superpowers/plans/2026-11-22-extreme-install-performance.md`

- [ ] **Step 1: Execute every unchecked task in the existing approved plan in order, using fresh implementer, spec-review, and quality-review passes per task.**

Keep default compression and sequential export behavior unchanged. Implement `--extreme`, worker validation, bounded parallel export, deterministic reassembly, independent retry, cleanup, and atomic metrics for x86_64, ARM64, and WSL. Reuse the existing dev dependency group and update docs without duplicating dependency declarations.

- [ ] **Step 2: Run all performance and regression tests**

Run the complete Python suite and syntax checks. Expected all performance profiles and updater regressions pass. Do not run parallel pacman transactions or destructive installation commands.

- [ ] **Step 3: Commit each completed performance task with the message specified by the existing plan, then record combined evidence in `STATUS.md`.**

### Task 5: Source and Image Certification

**Files:** `README.md`, `build-system/README.md`, `STATUS.md`

- [ ] **Step 1: Document and run source gates**

Document verified install commands, the development-only override, download/archive behavior, and performance options. Run full Python tests, `python -m compileall src tests build-system`, changed-shell `bash -n` and ShellCheck, and real CLI failure-path smoke tests. Record counts and the two allowed environment-only skips.

- [ ] **Step 2: Check image-build facilities**

Run `./scripts/check-container-runtime.sh` if present, `command -v dagger`, and `command -v qemu-system-x86_64`. Attempt the documented x86_64, ARM64, and WSL builds only with a working rootful runtime. Record exact blockers if unavailable.

- [ ] **Step 3: Measure and validate artifacts when facilities permit**

Compare default and extreme SquashFS wall time on the same rootfs, require the approved at-least-50-percent target or report the bottleneck, hash artifacts, and run disposable VM update/rollback checks. Never substitute host devices or stale artifacts.

- [ ] **Step 4: Commit evidence without overstating certification**

```bash
git add README.md build-system/README.md STATUS.md
git commit -m "test: record Arch source and image certification"
```

Full production readiness requires source and applicable image gates. Missing rootful runtime, architecture, VM, or bare-metal evidence remains an explicit blocker.

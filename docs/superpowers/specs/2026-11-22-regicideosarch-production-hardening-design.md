# RegicideOSArch Production Hardening Design

## Purpose

Bring the Arch updater to the same verified image trust, download, and extraction boundaries as the hardened RegicideOS updater, then complete the separately approved extreme-performance plan. Preserve pacman, A/B slot, bootloader, and build-pipeline behavior.

## Baseline

The current Python suite reports 79 passed and 2 environment-dependent skips. Despite that green suite:

- `_download` passes an unsupported `timeout` keyword to `urlretrieve`, writes directly over cached artifacts, and changes process-global socket timeout state.
- Installation has no SHA-256 argument or verification-before-use boundary.
- Tar extraction uses system `tar` directly without archive containment, metadata, or transactional-handoff checks.
- Test dependencies are undeclared.
- `docs/superpowers/plans/2026-11-22-extreme-install-performance.md` is approved but unimplemented.

## Updater Hardening

Require `--checksum` for production installation, with a mutually exclusive explicit development-only `--allow-unverified` override. Reject empty or malformed digests. Stage each input image into a private 0700 directory and 0600 file, then verify and consume those same staged bytes for both direct and A/B installation.

Use streamed downloads with connection/read bounds, Content-Length validation, unique same-directory temporary files, fsync, and atomic replacement. Interrupted, truncated, malformed, or failed downloads preserve the previous cache entry and clean temporary data without masking the primary error.

Validate every archive member before extraction. Reject absolute paths, parent traversal, escaping links, symlink pivots, device nodes, and FIFOs. Preserve rootfs mode bits and numeric ownership. Extract into a private container inside the destination Btrfs subvolume, then use same-subvolume renames with rollback. Incomplete rollback retains original data and reports the recovery path. Successful installation preserves destination-root metadata and cleans temporary containers.

Port the applicable hardened implementation and regression tests from `/var/home/a/code/RegicideOS`, retaining Arch-specific package and boot behavior. Do not replace `root_ab.py`, `boot_entry.py`, or pacman logic merely to reduce differences.

## Performance Work

After updater hardening is green, execute the existing extreme-performance specification and plan without changing its defaults, artifact formats, package ordering, or opt-in semantics. Its x86_64, ARM64, and WSL tests and metrics requirements remain in force. Reconcile shared dependency and documentation changes with the hardening work rather than duplicating them.

## Verification

Each defect fix begins with a failing regression test. Required source gates are the complete Python suite, `python -m compileall` on source and tests, changed-shell `bash -n` and ShellCheck checks, and real CLI verification/failure-path smoke tests. The suite may skip only documented root/loop or unavailable-infrastructure integration cases.

Build x86_64, ARM64, and WSL artifacts and run disposable VM checks where rootful Dagger and QEMU facilities exist. Record artifact hashes, measurements, and exact commands. Missing infrastructure remains an explicit certification blocker. No host block-device operation or bare-metal claim is allowed.

Untracked `ai-workforce/`, `research/`, and `scripts/` directories are pre-existing user work and remain untouched.

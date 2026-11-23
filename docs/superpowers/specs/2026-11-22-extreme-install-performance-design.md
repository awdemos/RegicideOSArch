# Extreme Install Performance Design

## Purpose

Add an opt-in extreme-performance mode to every RegicideOSArch build pipeline. Reduce compression and export time while preserving artifact formats, package behavior, post-install ordering, and existing defaults.

The target build paths are x86_64, ARM64, and WSL. Extreme mode intentionally trades larger artifacts and higher resource use for lower wall-clock time.

## Baseline Evidence

The historical x86_64 build in `logs/build-ai-workforce-20260718-230703.log` completed in approximately 22 minutes and 26 seconds. Its timestamps show:

- Post-install completed after approximately 13 minutes and 34 seconds.
- SquashFS creation started at approximately 1 minute and 54 seconds and finished at approximately 21 minutes and 48 seconds.
- SquashFS used zstd level 19 and 16 processors, making compression the dominant stage.
- Tarball creation and export took several additional minutes.

Current source inspection also found:

- x86_64 SquashFS defaults to four processors instead of using the available CPUs.
- xz is invoked through `tar -J`, which does not enable multithreading by default.
- x86_64 chunk exports are sequential.
- ARM64 duplicates compression logic and uses zstd level 19.
- WSL uses gzip without an extreme-speed profile.

The available review host has 16 CPUs and approximately 62 GiB of RAM. `mksquashfs` is not installed directly on the host, so real SquashFS verification must run through the existing Dagger build environment.

## Approach

Implement a shared performance-profile helper in `build-system/performance.py`. Use it from:

- `build-system/dagger_pipeline.py`
- `build-system/dagger_pipeline_arm64.py`
- `build-system/dagger_pipeline_wsl.py`
- `build-system/dagger_common.py` where shared compression behavior belongs

Add `--extreme` to all three command-line interfaces.

Do not parallelize pacman transactions or post-install scripts. Do not change package lists, installer behavior, artifact formats, or the default compression policy.

## Profiles

### Default

Existing behavior and artifact settings remain unchanged:

- x86_64 SquashFS uses zstd level 15 and four processors.
- ARM64 preserves its current zstd level 19 and automatic processor behavior.
- WSL preserves its current gzip behavior.
- x86_64 chunk exports remain sequential.

New metrics output is allowed, but default build settings and artifact contents must not be intentionally changed.

### Extreme

- xz tarball compression uses level 1 and all available CPUs.
- SquashFS uses zstd level 1 and all available CPUs.
- WSL gzip compression uses level 1 without adding a dependency.
- x86_64 chunk exports use bounded parallelism of up to four workers.
- Each worker retains independent retry handling.
- Downloaded chunks are reassembled in their original deterministic order.
- Partial outputs and downloaded chunks are removed on failure.

Extreme artifacts will be larger and may use substantially more CPU, memory, disk, and network bandwidth.

## Resource Controls

`REGICIDE_BUILD_JOBS` overrides the compression worker count. `REGICIDE_EXPORT_JOBS` overrides x86_64 export concurrency.

Both values must be positive integers. Invalid or zero values fail before a build starts. Export concurrency is capped at four to avoid recreating large-export transport failures. Without an override, extreme mode uses all available CPUs for parallel xz and SquashFS compression and up to four export workers. WSL gzip remains single-threaded.

## Metrics

Each pipeline records:

- Profile name and selected worker counts.
- Stage durations for rootfs construction, compression, export, SquashFS creation, ISO creation, and QCOW2 creation where applicable.
- Artifact sizes.

Metrics are written to these files:

- x86_64: `build-system/arch/output/regicide-build-metrics.json`
- ARM64: `build-system/arch/output/regicide-build-metrics-arm64.json`
- WSL: `build-system/arch/output/regicide-build-metrics-wsl.json`

A concise summary also appears on stdout. Metrics do not include secrets, environment-variable values, passphrases, or host-sensitive paths.

## Error Handling

Invalid profile or worker settings fail before Dagger starts expensive work. Unsupported compression settings fail explicitly.

Parallel export failures use the existing retry policy. Any final failure removes partial reassembled output and downloaded chunks. A failure in one worker does not permit another worker's partial output to be treated as a valid artifact.

Compression or export failures must not produce success metrics or misleading completion messages.

## Tests

Add `tests/test_performance.py` with deterministic unit tests for:

- Default and extreme settings for all pipelines.
- Generated xz, zstd, and gzip arguments.
- Worker override validation.
- CLI parsing for `--extreme`.
- Default sequential export behavior.
- Bounded parallel export with fake Dagger file objects.
- Independent retry behavior.
- Deterministic reassembly order.
- Cleanup after worker and reassembly failures.

Use no real Dagger operations, block devices, or destructive installation commands in unit tests.

Run the complete existing Python test suite and relevant syntax checks.

## Measured Verification

Build one x86_64 rootfs and reuse it for default and extreme SquashFS runs. This gives a same-source comparison without rebuilding packages twice.

Extreme mode must reduce SquashFS wall time by at least 50 percent on the available 16-core host. If it does not, tune the profile or report the remaining measured bottleneck. Do not claim success from unit tests alone.

Build the WSL and ARM64 paths to validate their complete command flows. If ARM64 infrastructure is unavailable, attempt the documented path and record the exact blocker. Source-only tests are not represented as a full ARM64 build.

Check tarball readability, SquashFS and ISO metadata, output sizes, and QCOW2 partition tables. Run existing disposable VM verification where the host supports it. No verification may target a host block device or perform a real installation.

## Documentation

Update the main and build-system documentation with:

- `--extreme` usage for all pipelines.
- Resource override examples.
- Artifact-size and resource-use tradeoffs.
- Metrics file locations and schema.
- Actual before-and-after measurements from the same-source comparison.

## Scope Boundaries

Do not modify the untracked `ai-workforce/`, `research/`, or `scripts/` directories already present in the working tree. Do not change unrelated installer, updater, or post-install code. Do not run a full OS installation or destructive disk operation.

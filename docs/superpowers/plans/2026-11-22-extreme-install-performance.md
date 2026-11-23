# Extreme Install Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a tested opt-in extreme-performance profile to the x86_64, ARM64, and WSL build pipelines, with faster compression, bounded parallel exports, and measured results.

**Architecture:** A shared `performance.py` module owns profile validation, compression arguments, resource overrides, and metrics. Existing pipelines keep their defaults and pass the profile into compression and export helpers. Pacman and post-install ordering remain unchanged.

**Tech Stack:** Python 3.11+, Dagger Python SDK (`dagger-io`), pytest, xz, gzip, SquashFS zstd, Dagger, JSON metrics.

---

## File Map

- `build-system/performance.py`: profile validation, compression arguments, CLI option, metrics.
- `build-system/dagger_common.py`: profile-aware tarball compression.
- `build-system/dagger_pipeline.py`: x86_64 profile wiring, SquashFS settings, parallel export, metrics.
- `build-system/dagger_pipeline_arm64.py`: ARM64 profile wiring and shared tarball helper.
- `build-system/dagger_pipeline_wsl.py`: WSL profile wiring and metrics.
- `tests/test_performance.py`: profiles, compression, exports, and metrics tests.
- `pyproject.toml`, `uv.lock`: reproducible test dependencies.
- `README.md`, `build-system/README.md`: usage, tradeoffs, and measured results.

### Task 1: Reproducible Tests and Shared Performance Helper

**Files:**
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Create: `build-system/performance.py`
- Create: `tests/test_performance.py`

- [ ] **Step 1: Declare test dependencies and write failing profile tests**

Add to `pyproject.toml` after `[project]` dependencies:

```toml
[project.optional-dependencies]
dev = [
    "pytest>=8",
    "dagger-io>=0.19",
]
```

Create `tests/test_performance.py`:

```python
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build-system"))

import performance


def test_default_and_extreme_profiles():
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        default = performance.PerformanceProfile.from_environment(False)
        extreme = performance.PerformanceProfile.from_environment(True)

    assert default.export_jobs == 1
    assert extreme.build_jobs == 16
    assert extreme.export_jobs == 4
    assert performance.tar_compression_environment(default, "xz") == {}
    assert performance.tar_compression_environment(extreme, "xz") == {"XZ_OPT": "-T16 -1"}
    assert performance.tar_compression_environment(extreme, "gzip") == {"GZIP": "-1"}

    assert performance.squashfs_arguments(default, 15, 4) == [
        "-comp", "zstd", "-Xcompression-level", "15", "-processors", "4",
    ]
    assert performance.squashfs_arguments(default, 19, None) == [
        "-comp", "zstd", "-Xcompression-level", "19",
    ]
    assert performance.squashfs_arguments(extreme, 15, 4) == [
        "-comp", "zstd", "-Xcompression-level", "1", "-processors", "16",
    ]


def test_worker_overrides_and_validation():
    env = {"REGICIDE_BUILD_JOBS": "8", "REGICIDE_EXPORT_JOBS": "2"}
    with mock.patch.dict(os.environ, env, clear=True):
        profile = performance.PerformanceProfile.from_environment(False)
        assert profile.build_jobs == 8
        assert profile.export_jobs == 2
        assert performance.tar_compression_environment(profile, "xz") == {"XZ_OPT": "-T8 -6"}
        assert performance.squashfs_arguments(profile, 15, 4)[-2:] == ["-processors", "8"]

    for name in ("REGICIDE_BUILD_JOBS", "REGICIDE_EXPORT_JOBS"):
        for value in ("0", "-1", "not-a-number"):
            with mock.patch.dict(os.environ, {name: value}, clear=True):
                with pytest.raises(ValueError, match="positive integer"):
                    performance.PerformanceProfile.from_environment(True)

    with mock.patch.dict(os.environ, {"REGICIDE_EXPORT_JOBS": "5"}, clear=True):
        with pytest.raises(ValueError, match="between 1 and 4"):
            performance.PerformanceProfile.from_environment(True)


def test_cli_option():
    import argparse
    parser = argparse.ArgumentParser()
    performance.add_performance_arguments(parser)
    assert parser.parse_args([]).extreme is False
    assert parser.parse_args(["--extreme"]).extreme is True


def test_metrics_are_atomic_and_contain_no_paths(tmp_path):
    output = tmp_path / "metrics.json"
    artifact = tmp_path / "artifact.img"
    artifact.write_bytes(b"1234")
    with mock.patch.dict(os.environ, {}, clear=True):
        profile = performance.PerformanceProfile.from_environment(True)
    metrics = performance.BuildMetrics(profile, output)
    with metrics.stage("squashfs"):
        time.sleep(0.001)
    metrics.record_artifact("squashfs", artifact)
    metrics.write()

    payload = json.loads(output.read_text())
    assert payload["profile"] == "extreme"
    assert payload["artifacts_bytes"] == {"squashfs": 4}
    assert payload["stages_seconds"]["squashfs"] >= 0
    assert payload["total_seconds"] >= 0
    assert str(tmp_path) not in json.dumps(payload)
    assert not output.with_name("metrics.json.tmp").exists()


def test_metrics_filenames_are_distinct():
    assert len(set(performance.METRICS_FILENAMES.values())) == 3
    assert performance.METRICS_FILENAMES == {
        "x86_64": "regicide-build-metrics.json",
        "arm64": "regicide-build-metrics-arm64.json",
        "wsl": "regicide-build-metrics-wsl.json",
    }
```

Run:

```bash
uv sync --extra dev
uv run --extra dev python -m pytest tests/test_performance.py -v
```

Expected: FAIL because `build-system/performance.py` does not exist.

- [ ] **Step 2: Implement the shared helper**

Create `build-system/performance.py`:

```python
import argparse
import json
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


METRICS_FILENAMES = {
    "x86_64": "regicide-build-metrics.json",
    "arm64": "regicide-build-metrics-arm64.json",
    "wsl": "regicide-build-metrics-wsl.json",
}


def _positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class PerformanceProfile:
    extreme: bool
    build_jobs: int
    export_jobs: int

    @classmethod
    def from_environment(cls, extreme: bool = False) -> "PerformanceProfile":
        build_jobs = _positive_int_env("REGICIDE_BUILD_JOBS", os.cpu_count() or 4)
        export_default = min(4, build_jobs) if extreme else 1
        export_jobs = _positive_int_env("REGICIDE_EXPORT_JOBS", export_default)
        if export_jobs > 4:
            raise ValueError("REGICIDE_EXPORT_JOBS must be between 1 and 4")
        return cls(extreme=extreme, build_jobs=build_jobs, export_jobs=export_jobs)


def add_performance_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--extreme",
        action="store_true",
        help="Prioritize build speed with faster compression and parallel exports",
    )


def tar_compression_environment(profile: PerformanceProfile, compression: str) -> dict[str, str]:
    if compression == "xz":
        if profile.extreme or "REGICIDE_BUILD_JOBS" in os.environ:
            level = 1 if profile.extreme else 6
            return {"XZ_OPT": f"-T{profile.build_jobs} -{level}"}
        return {}
    if compression == "gzip":
        return {"GZIP": "-1"} if profile.extreme else {}
    raise ValueError(f"Unsupported compression: {compression}")


def squashfs_arguments(
    profile: PerformanceProfile,
    default_level: int,
    default_processors: int | None,
) -> list[str]:
    level = 1 if profile.extreme else default_level
    if profile.extreme or "REGICIDE_BUILD_JOBS" in os.environ:
        processors = profile.build_jobs
    else:
        processors = default_processors
    args = ["-comp", "zstd", "-Xcompression-level", str(level)]
    if processors is not None:
        args.extend(["-processors", str(processors)])
    return args


class BuildMetrics:
    def __init__(self, profile: PerformanceProfile, output_path: Path):
        self.profile = profile
        self.output_path = output_path
        self.started = time.monotonic()
        self.stages: dict[str, float] = {}
        self.artifacts: dict[str, int] = {}

    @contextmanager
    def stage(self, name: str):
        started = time.monotonic()
        try:
            yield
        finally:
            self.stages[name] = round(time.monotonic() - started, 3)

    def record_artifact(self, name: str, path: Path) -> None:
        self.artifacts[name] = path.stat().st_size

    def write(self) -> None:
        payload = {
            "profile": "extreme" if self.profile.extreme else "default",
            "build_jobs": self.profile.build_jobs,
            "export_jobs": self.profile.export_jobs,
            "stages_seconds": self.stages,
            "total_seconds": round(time.monotonic() - self.started, 3),
            "artifacts_bytes": self.artifacts,
        }
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.output_path.with_name(self.output_path.name + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        temporary.replace(self.output_path)
```

Run:

```bash
uv run --extra dev python -m pytest tests/test_performance.py -v
```

Expected: all profile and metrics tests PASS.

- [ ] **Step 3: Run the complete baseline suite**

Run: `uv run --extra dev python -m pytest`
Expected: the new tests plus the existing 79 passes succeed, with the existing two skips.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml uv.lock build-system/performance.py tests/test_performance.py docs/superpowers/plans/2026-11-22-extreme-install-performance.md
git commit -S -m "feat: add shared build performance profiles"
```

### Task 2: x86_64 Compression Integration

**Files:**
- Modify: `build-system/dagger_common.py:1-5,250-278`
- Modify: `build-system/dagger_pipeline.py:158-198,201-239,552-648,673-716`
- Modify: `tests/test_performance.py`

- [ ] **Step 1: Add a failing tarball integration test**

Append to `tests/test_performance.py`:

```python
def test_rootfs_tarball_uses_extreme_xz():
    import dagger_common

    class Container:
        def __init__(self):
            self.commands = []

        def with_exec(self, command):
            self.commands.append(command)
            return self

    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        profile = performance.PerformanceProfile.from_environment(True)
    container = Container()
    result = dagger_common.create_rootfs_tarball(
        container, "regicide-arch.tar.xz", compression="xz", profile=profile
    )
    assert result is container
    command = container.commands[0][2]
    assert "XZ_OPT='-T16 -1' tar -cpJf" in command
```

Run: `uv run --extra dev python -m pytest tests/test_performance.py::test_rootfs_tarball_uses_extreme_xz -v`
Expected: FAIL because `create_rootfs_tarball` has no `profile` parameter.

- [ ] **Step 2: Make shared tarball compression profile-aware**

In `build-system/dagger_common.py`, import `shlex` and `performance`. Replace `create_rootfs_tarball` with:

```python
def create_rootfs_tarball(
    container: dagger.Container,
    tarball_name: str,
    compression: str = "xz",
    profile: performance.PerformanceProfile | None = None,
) -> dagger.Container:
    """Create a compressed rootfs tarball from the container rootfs."""
    profile = profile or performance.PerformanceProfile.from_environment(False)
    rootfs_dir = "/var/tmp/regicide-root"
    tarball_path = f"/var/tmp/{tarball_name}"

    if compression == "gzip":
        tar_flags = "-czpf"
    elif compression == "xz":
        tar_flags = "-cpJf"
    else:
        raise ValueError(f"Unsupported compression: {compression}")

    environment = performance.tar_compression_environment(profile, compression)
    prefix = " ".join(f"{key}={shlex.quote(value)}" for key, value in environment.items())
    if prefix:
        prefix += " "

    return container.with_exec(
        [
            "bash", "-c",
            f"mkdir -p {rootfs_dir} && "
            f"{prefix}tar {tar_flags} {tarball_path} "
            "--exclude=/dev --exclude=/proc --exclude=/sys --exclude=/run "
            "--exclude=/tmp --exclude=/var/tmp --exclude=/src --exclude=/work "
            "--exclude=/var/cache/pacman/pkg --exclude=/var/lib/pacman/sync "
            "--exclude=/regicide-arch.img --exclude=/regicide-arch.qcow2 "
            "--exclude=/regicide-arch.tar --exclude=/regicide-arch.tar.xz "
            "--exclude=/regicide-arch.tar.gz /",
        ]
    )
```

- [ ] **Step 3: Wire the x86_64 profile into rootfs and SquashFS**

In `build-system/dagger_pipeline.py`, add `import performance`.

Change `build_arch_cosmic` to accept `profile: performance.PerformanceProfile` and pass it to `create_rootfs_tarball`:

```python
async def build_arch_cosmic(
    client: dagger.Client,
    enable_nvidia: bool = True,
    defer_flatpaks: bool = True,
    profile: performance.PerformanceProfile | None = None,
) -> dagger.Container:
    profile = profile or performance.PerformanceProfile.from_environment(False)
    src = dagger_common.project_source_directory(client)
    base = dagger_common.arch_base_container(client)
    seeded = dagger_common.seed_pacman_cache(base, client)
    with_packages = dagger_common.install_packages(seeded, "vm")
    with_packages = dagger_common.save_pacman_cache(with_packages, client)
    nvidia_flag = "1" if enable_nvidia else "0"
    flatpaks_flag = "1" if defer_flatpaks else "0"
    with_post = dagger_common.run_post_install(
        with_packages,
        src,
        "post-install.sh",
        {
            "REGICIDE_ENABLE_NVIDIA": nvidia_flag,
            "REGICIDE_DEFER_FLATPAKS": flatpaks_flag,
        },
    )
    with_post = dagger_common.save_pacman_cache(with_post, client)
    return dagger_common.create_rootfs_tarball(
        with_post,
        "regicide-arch.tar.xz",
        compression="xz",
        profile=profile,
    )
```

In `build_iso`, add `profile: performance.PerformanceProfile | None = None`, resolve the default, and replace the hardcoded SquashFS arguments:

```python
    profile = profile or performance.PerformanceProfile.from_environment(False)
    squashfs_args = performance.squashfs_arguments(
        profile,
        default_level=compression_level,
        default_processors=processors,
    )
    builder = (
        builder
        .with_file("/tmp/regicide-arch.tar.xz", tarball)
        .with_exec(["mkdir", "-p", "/tmp/rootfs"])
        .with_exec([
            "tar", "-C", "/tmp/rootfs", "-xpJf", "/tmp/regicide-arch.tar.xz",
        ])
        .with_exec([
            "mksquashfs", "/tmp/rootfs", "/tmp/regicide-arch.img",
            *squashfs_args,
        ])
    )
```

After `args = parser.parse_args()`, add:

```python
    profile = performance.PerformanceProfile.from_environment(args.extreme)
```

Add `performance.add_performance_arguments(parser)` immediately before `args = parser.parse_args()`. Pass `profile=profile` into `build_arch_cosmic` and `build_iso`.

Run:

```bash
uv run --extra dev python -m pytest tests/test_performance.py -v
python3 -m py_compile build-system/performance.py build-system/dagger_common.py build-system/dagger_pipeline.py
```

Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add build-system/dagger_common.py build-system/dagger_pipeline.py tests/test_performance.py
git commit -S -m "feat: add extreme x86 compression profile"
```

### Task 3: Bounded Parallel x86_64 Exports

**Files:**
- Modify: `build-system/dagger_pipeline.py:469-549,686-716`
- Modify: `tests/test_performance.py`

- [ ] **Step 1: Add failing export tests**

Append to `tests/test_performance.py`:

```python
class FakeExportContainer:
    def __init__(self, tracker, failures=None):
        self.tracker = tracker
        self.failures = failures or {}

    def with_exec(self, _command):
        return self

    def directory(self, _path):
        class Directory:
            async def entries(inner):
                return sorted(self.tracker["attempts"])

        return Directory()

    def file(self, path):
        name = Path(path).name
        container = self

        class File:
            async def export(inner, destination):
                attempts = container.tracker["attempts"]
                attempts[name] = attempts.get(name, 0) + 1
                container.tracker["active"] += 1
                container.tracker["max_active"] = max(
                    container.tracker["max_active"], container.tracker["active"]
                )
                try:
                    await asyncio.sleep(0.01 if name.endswith("0000") else 0.03)
                    if attempts[name] <= container.failures.get(name, 0):
                        import dagger
                        raise dagger.TransportError("transient")
                    Path(destination).write_bytes((name + "\n").encode())
                finally:
                    container.tracker["active"] -= 1

        return File()


def export_tracker(names):
    return {
        "attempts": {name: 0 for name in names},
        "active": 0,
        "max_active": 0,
    }


def test_parallel_export_is_bounded_and_ordered(tmp_path):
    import dagger_pipeline
    names = ["regicide.tar.chunk_0002", "regicide.tar.chunk_0000", "regicide.tar.chunk_0001"]
    tracker = export_tracker(names)
    container = FakeExportContainer(tracker)
    output = tmp_path / "regicide.tar"
    asyncio.run(dagger_pipeline.export_tarball_in_chunks(
        container, "/var/tmp/regicide.tar", output, export_jobs=3
    ))
    assert tracker["max_active"] == 3
    expected = b"".join((name + "\n").encode() for name in sorted(names))
    assert output.read_bytes() == expected
    assert not list(tmp_path.glob("*.chunk_*"))


def test_default_export_is_sequential(tmp_path):
    import dagger_pipeline
    names = ["regicide.tar.chunk_0000", "regicide.tar.chunk_0001"]
    tracker = export_tracker(names)
    container = FakeExportContainer(tracker)
    output = tmp_path / "regicide.tar"
    asyncio.run(dagger_pipeline.export_tarball_in_chunks(container, "/var/tmp/regicide.tar", output))
    assert tracker["max_active"] == 1


def test_export_retries_and_cleans_failures(tmp_path):
    import dagger_pipeline
    names = ["regicide.tar.chunk_0000", "regicide.tar.chunk_0001"]
    tracker = export_tracker(names)
    container = FakeExportContainer(tracker, failures={names[0]: 1})
    output = tmp_path / "regicide.tar"
    asyncio.run(dagger_pipeline.export_tarball_in_chunks(
        container, "/var/tmp/regicide.tar", output, export_jobs=2
    ))
    assert tracker["attempts"][names[0]] == 2

    tracker = export_tracker(names)
    failing = FakeExportContainer(tracker, failures={names[0]: 99})
    with pytest.raises(BaseException):
        asyncio.run(dagger_pipeline.export_tarball_in_chunks(
            failing, "/var/tmp/regicide.tar", output, export_jobs=2
        ))
    assert not output.exists()
    assert not list(tmp_path.glob("*.chunk_*"))
```

Run: `uv run --extra dev python -m pytest tests/test_performance.py -k export -v`
Expected: FAIL because `export_tarball_in_chunks` has no `export_jobs` parameter.

- [ ] **Step 2: Implement bounded parallel export**

In `build-system/dagger_pipeline.py`, add before `export_tarball_in_chunks`:

```python
async def _export_chunks_parallel(
    split_container: dagger.Container,
    chunk_dir: str,
    chunk_names: list[str],
    local_path: Path,
    export_jobs: int,
) -> list[Path]:
    semaphore = asyncio.Semaphore(export_jobs)
    chunk_files: dict[str, Path] = {}

    async def export_one(name: str) -> None:
        async with semaphore:
            local_chunk = local_path.parent / name
            await _export_file_with_retry(
                split_container.file(f"{chunk_dir}/{name}"), local_chunk
            )
            chunk_files[name] = local_chunk

    async with asyncio.TaskGroup() as group:
        for name in chunk_names:
            group.create_task(export_one(name))
    return [chunk_files[name] for name in chunk_names]
```

Change the signature to `export_tarball_in_chunks(..., export_jobs: int = 1)`. At its start, validate `if not 1 <= export_jobs <= 4: raise ValueError("export_jobs must be between 1 and 4")`.

Replace the sequential export loop and reassembly block with:

```python
    chunk_files: list[Path] = []
    try:
        if export_jobs == 1:
            for name in chunk_names:
                local_chunk = local_path.parent / name
                await _export_file_with_retry(split_container.file(f"{chunk_dir}/{name}"), local_chunk)
                chunk_files.append(local_chunk)
        else:
            chunk_files = await _export_chunks_parallel(
                split_container, chunk_dir, chunk_names, local_path, export_jobs
            )

        with local_path.open("wb") as out:
            for chunk in chunk_files:
                with chunk.open("rb") as src:
                    while True:
                        data = src.read(8 * 1024 * 1024)
                        if not data:
                            break
                        out.write(data)
    except BaseException:
        for chunk in chunk_files:
            chunk.unlink(missing_ok=True)
        local_path.unlink(missing_ok=True)
        raise

    total_size = local_path.stat().st_size
    for chunk in chunk_files:
        chunk.unlink()
```

Pass `export_jobs=profile.export_jobs` at both `export_tarball_in_chunks` call sites.

Run: `uv run --extra dev python -m pytest tests/test_performance.py -v`
Expected: all tests PASS.

- [ ] **Step 3: Commit**

```bash
git add build-system/dagger_pipeline.py tests/test_performance.py
git commit -S -m "perf: parallelize x86 artifact exports"
```

### Task 4: ARM64 and WSL Integration

**Files:**
- Modify: `build-system/dagger_common.py` (explicit options preserve ARM64's legacy tarball exclusions)
- Modify: `build-system/dagger_pipeline_arm64.py`
- Modify: `build-system/dagger_pipeline_wsl.py`
- Modify: `tests/test_performance.py`

- [ ] **Step 1: Add failing integration signature tests**

Append to `tests/test_performance.py`:

```python
def test_arm64_and_wsl_accept_profiles():
    import dagger_pipeline_arm64
    import dagger_pipeline_wsl
    import inspect

    assert "profile" in inspect.signature(dagger_pipeline_arm64.build_arch_cosmic_arm64).parameters
    assert "profile" in inspect.signature(dagger_pipeline_arm64.build_iso).parameters
    assert "profile" in inspect.signature(dagger_pipeline_wsl.build_wsl_rootfs).parameters
```

Run: `uv run --extra dev python -m pytest tests/test_performance.py::test_arm64_and_wsl_accept_profiles -v`
Expected: FAIL because the functions lack `profile` parameters.

- [ ] **Step 2: Integrate ARM64**

In `build-system/dagger_pipeline_arm64.py`, import `performance`.

Add `profile: performance.PerformanceProfile | None = None` to `build_arch_cosmic_arm64`, resolve it, and replace the inline tarball `with_exec` with:

```python
    profile = profile or performance.PerformanceProfile.from_environment(False)
    return dagger_common.create_rootfs_tarball(
        with_post,
        "regicide-arch.tar.xz",
        compression="xz",
        profile=profile,
    )
```

Add the same optional profile to `build_iso`, resolve it, and replace the `mksquashfs` exec with:

```python
    squashfs_args = performance.squashfs_arguments(
        profile,
        default_level=19,
        default_processors=None,
    )
    builder = (
        builder
        .with_file("/tmp/regicide-arch.tar.xz", tarball)
        .with_exec(["mkdir", "-p", "/tmp/rootfs"])
        .with_exec([
            "tar", "-C", "/tmp/rootfs", "-xpJf", "/tmp/regicide-arch.tar.xz",
        ])
        .with_exec([
            "mksquashfs", "/tmp/rootfs", "/tmp/regicide-arch.img",
            *squashfs_args,
        ])
    )
```

Before `args = parser.parse_args()`, add `performance.add_performance_arguments(parser)`. After parsing, add `profile = performance.PerformanceProfile.from_environment(args.extreme)`. Pass the profile to both build functions.

- [ ] **Step 3: Integrate WSL**

In `build-system/dagger_pipeline_wsl.py`, import `performance`.

Add `profile: performance.PerformanceProfile | None = None` to `build_wsl_rootfs`, resolve it, and pass it to `create_rootfs_tarball`:

```python
    profile = profile or performance.PerformanceProfile.from_environment(False)
    return dagger_common.create_rootfs_tarball(
        with_post,
        "regicide-arch-wsl.tar.gz",
        compression="gzip",
        profile=profile,
    )
```

Before `args = parser.parse_args()`, add `performance.add_performance_arguments(parser)`. After parsing, add `profile = performance.PerformanceProfile.from_environment(args.extreme)` and pass it to `build_wsl_rootfs`.

Run:

```bash
uv run --extra dev python -m pytest tests/test_performance.py -v
python3 -m py_compile build-system/dagger_pipeline_arm64.py build-system/dagger_pipeline_wsl.py
```

Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add build-system/dagger_pipeline_arm64.py build-system/dagger_pipeline_wsl.py tests/test_performance.py
git commit -S -m "feat: add extreme ARM64 and WSL profiles"
```

### Task 5: Instrument Metrics and Document Usage

**Files:**
- Modify: `build-system/dagger_pipeline.py`
- Modify: `build-system/dagger_pipeline_arm64.py`
- Modify: `build-system/dagger_pipeline_wsl.py`
- Modify: `tests/test_performance.py`
- Modify: `README.md`
- Modify: `build-system/README.md`

- [ ] **Step 1: Add failing instrumentation checks**

Append to `tests/test_performance.py`:

```python
def test_all_pipelines_instrument_metrics():
    expected = {
        "dagger_pipeline.py": "x86_64",
        "dagger_pipeline_arm64.py": "arm64",
        "dagger_pipeline_wsl.py": "wsl",
    }
    for filename, key in expected.items():
        source = (ROOT / "build-system" / filename).read_text()
        assert "BuildMetrics" in source
        assert f'METRICS_FILENAMES["{key}"]' in source
        assert "metrics.write()" in source
```

Run: `uv run --extra dev python -m pytest tests/test_performance.py::test_all_pipelines_instrument_metrics -v`
Expected: FAIL because the pipelines do not yet use `BuildMetrics`.

- [ ] **Step 2: Instrument x86_64**

After `out_dir` is defined, add:

```python
    metrics = performance.BuildMetrics(
        profile,
        out_dir / performance.METRICS_FILENAMES["x86_64"],
    )
```

Wrap rootfs creation and export in `with metrics.stage("rootfs"):`, SquashFS creation and export in `with metrics.stage("squashfs"):`, ISO creation in `with metrics.stage("iso"):`, and the QCOW2 block in `with metrics.stage("qcow2"):`.

Before the end of `main`, add:

```python
    metrics.record_artifact("rootfs_tarball", tarball_path)
    metrics.record_artifact("squashfs", squashfs_path)
    if args.iso:
        metrics.record_artifact("live_iso", out_dir / "regicide-arch.iso")
    if args.qcow2 or args.encrypt:
        metrics.record_artifact("qcow2", qcow2_output)
    metrics.write()
    print(f"Build metrics: {out_dir / performance.METRICS_FILENAMES['x86_64']}")
```

- [ ] **Step 3: Instrument ARM64 and WSL**

For ARM64, create metrics immediately after `out_dir = Path("build-system/arch/output")`:

```python
    metrics = performance.BuildMetrics(
        profile,
        out_dir / performance.METRICS_FILENAMES["arm64"],
    )
```

Wrap rootfs construction and export, SquashFS creation, and QCOW2 creation in their respective stages. Record `rootfs_tarball`, `squashfs`, and optional `qcow2`, then call `metrics.write()` and print the metrics path.

For WSL, create metrics after `output_path` is defined:

```python
    metrics = performance.BuildMetrics(
        profile,
        out_dir / performance.METRICS_FILENAMES["wsl"],
    )
```

Wrap rootfs construction and export in `with metrics.stage("rootfs"):` and finish with:

```python
    metrics.record_artifact("wsl_rootfs", output_path)
    metrics.write()
    print(f"Build metrics: {out_dir / performance.METRICS_FILENAMES['wsl']}")
```

Run:

```bash
uv run --extra dev python -m pytest -v
python3 -m py_compile build-system/dagger_pipeline.py build-system/dagger_pipeline_arm64.py build-system/dagger_pipeline_wsl.py
```

Expected: all tests PASS.

- [ ] **Step 4: Document the feature**

Add this section to `README.md` and a matching entry to `build-system/README.md`:

````markdown
## Extreme build performance

Use `--extreme` to prioritize build speed over artifact size:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_arm64.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_wsl.py --plain --extreme
```

Extreme mode uses level 1 compression. Parallel xz and SquashFS compression use all available CPU cores by default; WSL gzip remains single-threaded. The x86_64 pipeline also exports up to four artifact chunks concurrently. Artifacts are larger, and CPU, memory, disk, and network usage increase. Default build behavior is unchanged.

Set `REGICIDE_BUILD_JOBS` to cap compression workers or `REGICIDE_EXPORT_JOBS` to cap x86_64 export workers. Values must be positive integers, and export concurrency is limited to four.

Metrics are written under `build-system/arch/output/` as `regicide-build-metrics.json`, `regicide-build-metrics-arm64.json`, and `regicide-build-metrics-wsl.json`. Each file contains the selected profile, stage durations, total duration, and artifact sizes without secrets or host paths.
````

- [ ] **Step 5: Commit**

```bash
git add build-system/dagger_pipeline.py build-system/dagger_pipeline_arm64.py build-system/dagger_pipeline_wsl.py tests/test_performance.py README.md build-system/README.md
git commit -S -m "feat: add build performance metrics and documentation"
```

### Task 6: Measured End-to-End Verification

**Files:**
- Verify: all modified pipeline files.
- Modify: `README.md`, `build-system/README.md` with actual results.
- Verify: `build-system/arch/output/regicide-build-metrics*.json`.

- [ ] **Step 1: Run the x86_64 extreme build with ISO generation**

Run:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme --iso
cp build-system/arch/output/regicide-build-metrics.json build-system/arch/output/regicide-build-metrics-extreme.json
```

Expected: rootfs, SquashFS, and ISO are produced and the metrics file records extreme mode. Do not invoke a real installation or host block-device operation.

- [ ] **Step 2: Run same-source default SquashFS comparison**

Run:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain \
  --from-tarball build-system/arch/output/regicide-arch.tar.xz
cp build-system/arch/output/regicide-build-metrics.json build-system/arch/output/regicide-build-metrics-default.json
python3 - <<'PY'
import json
from pathlib import Path
root = Path('build-system/arch/output')
default = json.loads((root / 'regicide-build-metrics-default.json').read_text())
extreme = json.loads((root / 'regicide-build-metrics-extreme.json').read_text())
default_time = default['stages_seconds']['squashfs']
extreme_time = extreme['stages_seconds']['squashfs']
reduction = (default_time - extreme_time) / default_time * 100
print(f'Default SquashFS: {default_time:.3f}s')
print(f'Extreme SquashFS: {extreme_time:.3f}s')
print(f'Reduction: {reduction:.1f}%')
assert reduction >= 50, 'Extreme mode did not meet the 50% SquashFS reduction gate'
PY
```

Expected: at least 50% lower SquashFS wall time. If this fails, record the remaining measured bottleneck and do not claim the performance gate passed.

- [ ] **Step 3: Build WSL and ARM64 extreme artifacts**

Run separately to avoid resource contention:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_wsl.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_arm64.py --plain --extreme
```

Expected: WSL and ARM64 artifacts and distinct metrics files are produced. If ARM64 infrastructure fails, capture the exact Dagger or emulation error and keep that verification explicitly blocked.

- [ ] **Step 4: Validate artifact structure**

Run on successful artifacts:

```bash
tar -tf build-system/arch/output/regicide-arch.tar.xz >/dev/null
tar -tzf build-system/arch/output/regicide-arch-wsl.tar.gz >/dev/null
file build-system/arch/output/regicide-arch.img build-system/arch/output/regicide-arch.iso
python3 - <<'PY'
import json
from pathlib import Path
root = Path('build-system/arch/output')
for path in root.glob('regicide-build-metrics*.json'):
    payload = json.loads(path.read_text())
    assert payload['stages_seconds']
    assert payload['total_seconds'] >= 0
    assert payload['artifacts_bytes']
    assert all(size > 0 for size in payload['artifacts_bytes'].values())
    print(path.name, payload['profile'], payload['artifacts_bytes'])
PY
```

Expected: tar reads succeed, `file` identifies SquashFS and ISO data correctly, and every successful metrics file has durations and nonzero artifact sizes.

For QCOW2 verification, use the documented builder only if the current environment already permits it without new privilege escalation. Do not invoke `sudo` without separate explicit approval. If that boundary blocks QCOW2 construction, record it as a verification blocker rather than bypassing it.

- [ ] **Step 5: Run final tests and record actual results**

Run:

```bash
uv run --extra dev python -m pytest
python3 -m py_compile build-system/performance.py build-system/dagger_common.py build-system/dagger_pipeline.py build-system/dagger_pipeline_arm64.py build-system/dagger_pipeline_wsl.py
git diff --check
git status --short
```

Expected: all tests pass and no whitespace errors. Existing untracked `ai-workforce/`, `research/`, and `scripts/` directories remain untouched.

Add the measured default and extreme SquashFS durations, percentage reduction, artifact sizes, and any infrastructure blockers to `README.md` and `build-system/README.md`.

Commit:

```bash
git add README.md build-system/README.md
git commit -S -m "docs: record extreme build benchmark results"
```

- [ ] **Step 6: Confirm the final diff and publish**

Run:

```bash
git log --oneline -7
git status --short
git push origin main
```

Expected: only intended performance, test, metrics, and documentation changes are included. Publication preserves all unrelated user files.

import asyncio
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build-system"))

import dagger_common
import dagger_pipeline
import performance


class RecordingContainer:
    def __init__(self):
        self.commands = []

    def from_(self, image):
        return self

    def with_exec(self, command, **kwargs):
        self.commands.append(command)
        return self

    def with_file(self, path, source):
        return self

    def with_mounted_cache(self, path, cache):
        return self

    def without_mount(self, path):
        return self


class RecordingClient:
    def __init__(self):
        self.builder = RecordingContainer()

    def container(self):
        return self.builder

    def cache_volume(self, name):
        return object()


def test_rootfs_tarball_uses_extreme_xz():
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        profile = performance.PerformanceProfile.from_environment(True)
        container = RecordingContainer()
        result = dagger_common.create_rootfs_tarball(
            container,
            "regicide-arch.tar.xz",
            compression="xz",
            profile=profile,
        )

    assert result is container
    assert "XZ_OPT='-T16 -1' tar -cpJf" in container.commands[0][2]


def test_rootfs_tarball_default_behavior_is_unchanged():
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        container = RecordingContainer()
        result = dagger_common.create_rootfs_tarball(container, "regicide-arch.tar.xz")

    assert result is container
    assert container.commands == [[
        "bash",
        "-c",
        "mkdir -p /var/tmp/regicide-root && "
        "tar -cpJf /var/tmp/regicide-arch.tar.xz "
        "--exclude=/dev --exclude=/proc --exclude=/sys --exclude=/run "
        "--exclude=/tmp --exclude=/var/tmp --exclude=/src --exclude=/work "
        "--exclude=/var/cache/pacman/pkg --exclude=/var/lib/pacman/sync "
        "--exclude=/regicide-arch.img --exclude=/regicide-arch.qcow2 "
        "--exclude=/regicide-arch.tar --exclude=/regicide-arch.tar.xz "
        "--exclude=/regicide-arch.tar.gz /",
    ]]


def test_rootfs_tarball_uses_extreme_gzip():
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        profile = performance.PerformanceProfile.from_environment(True)
        container = RecordingContainer()
        result = dagger_common.create_rootfs_tarball(
            container,
            "regicide-arch.tar.gz",
            compression="gzip",
            profile=profile,
        )

    assert result is container
    assert "GZIP=-1 tar -czpf /var/tmp/regicide-arch.tar.gz" in container.commands[0][2]


def test_rootfs_tarball_rejects_unsupported_compression():
    container = RecordingContainer()
    with mock.patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError, match="Unsupported compression: bzip2"):
            dagger_common.create_rootfs_tarball(
                container,
                "regicide-arch.tar.bz2",
                compression="bzip2",
            )
    assert container.commands == []


@pytest.mark.parametrize(
    ("extreme", "level", "processors"),
    [(False, "15", "4"), (True, "1", "16")],
)
def test_x86_squashfs_arguments_follow_profile(extreme, level, processors):
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        profile = performance.PerformanceProfile.from_environment(extreme)
        client = RecordingClient()
        result = asyncio.run(dagger_pipeline.build_iso(
            client,
            object(),
            compression_level=15,
            processors=4,
            profile=profile,
        ))

    assert result is client.builder
    command = next(command for command in client.builder.commands if command[0] == "mksquashfs")
    assert command == [
        "mksquashfs", "/tmp/rootfs", "/tmp/regicide-arch.img",
        "-comp", "zstd", "-Xcompression-level", level,
        "-processors", processors,
    ]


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
        with pytest.raises(ValueError, match="Unsupported compression"):
            performance.tar_compression_environment(default, "bzip2")

        assert performance.squashfs_arguments(default, 15, 4) == [
            "-comp", "zstd", "-Xcompression-level", "15", "-processors", "4",
        ]
        assert performance.squashfs_arguments(default, 19, None) == [
            "-comp", "zstd", "-Xcompression-level", "19",
        ]
        assert performance.squashfs_arguments(extreme, 15, 4) == [
            "-comp", "zstd", "-Xcompression-level", "1", "-processors", "16",
        ]


def test_profile_arguments_are_stable_when_environment_changes():
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        default = performance.PerformanceProfile.from_environment(False)

    with mock.patch.dict(os.environ, {"REGICIDE_BUILD_JOBS": "8"}, clear=True):
        assert performance.tar_compression_environment(default, "xz") == {}
        assert performance.squashfs_arguments(default, 15, 4)[-2:] == ["-processors", "4"]
        overridden = performance.PerformanceProfile.from_environment(False)

    with mock.patch.dict(os.environ, {}, clear=True):
        assert performance.tar_compression_environment(overridden, "xz") == {"XZ_OPT": "-T8 -6"}
        assert performance.squashfs_arguments(overridden, 15, 4)[-2:] == ["-processors", "8"]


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
    output = tmp_path / "nested" / "metrics.json"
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
    assert payload["build_jobs"] == profile.build_jobs
    assert payload["export_jobs"] == profile.export_jobs
    assert payload["artifacts_bytes"] == {"squashfs": 4}
    assert payload["stages_seconds"]["squashfs"] >= 0
    assert payload["total_seconds"] >= 0
    assert str(tmp_path) not in json.dumps(payload)
    assert not output.with_name("metrics.json.tmp").exists()


def test_metrics_concurrent_writers_use_unique_temporary_files(tmp_path):
    output = tmp_path / "metrics.json"
    profile = performance.PerformanceProfile(False, 4, 1)
    first = performance.BuildMetrics(profile, output)
    first.stages["writer"] = 1.0
    second = performance.BuildMetrics(profile, output)
    second.stages["writer"] = 2.0
    barrier = threading.Barrier(2)
    original_replace = Path.replace

    def synchronized_replace(self, target):
        barrier.wait()
        return original_replace(self, target)

    with mock.patch.object(Path, "replace", synchronized_replace):
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(metrics.write) for metrics in (first, second)]
            for future in futures:
                future.result()

    assert json.loads(output.read_text())["stages_seconds"]["writer"] in (1.0, 2.0)
    assert list(tmp_path.iterdir()) == [output]


def test_metrics_failed_replace_preserves_existing_file(tmp_path):
    output = tmp_path / "metrics.json"
    previous = b'{"profile": "default", "valid": true}\n'
    output.write_bytes(previous)
    profile = performance.PerformanceProfile(False, 4, 1)
    metrics = performance.BuildMetrics(profile, output)

    with mock.patch.object(Path, "replace", side_effect=OSError("replace failed")):
        with pytest.raises(OSError, match="replace failed"):
            metrics.write()

    assert output.read_bytes() == previous
    assert list(tmp_path.iterdir()) == [output]


def test_metrics_filenames_are_distinct():
    assert len(set(performance.METRICS_FILENAMES.values())) == 3
    assert performance.METRICS_FILENAMES == {
        "x86_64": "regicide-build-metrics.json",
        "arm64": "regicide-build-metrics-arm64.json",
        "wsl": "regicide-build-metrics-wsl.json",
    }

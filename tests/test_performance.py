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

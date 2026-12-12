import asyncio
import inspect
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
import dagger_pipeline_arm64
import dagger_pipeline_wsl
import performance


class RecordingContainer:
    def __init__(self):
        self.commands = []
        self.environment = {}

    def from_(self, image):
        return self

    def with_exec(self, command, **kwargs):
        self.commands.append(command)
        return self

    def with_file(self, path, source):
        return self

    def with_new_file(self, path, content, **kwargs):
        return self

    def with_env_variable(self, name, value):
        self.environment[name] = value
        return self

    def with_directory(self, path, source):
        return self

    def file(self, path):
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

    def host(self):
        return self

    def directory(self, path, exclude=None):
        return object()

    def file(self, path):
        return object()


class FakeExportContainer:
    def __init__(self, transient_failures=None, persistent_failures=None):
        self.chunk_names = ["chunk_0002", "chunk_0000", "chunk_0001"]
        self.transient_failures = transient_failures or set()
        self.persistent_failures = persistent_failures or set()
        self.attempts = {}
        self.commands = []
        self.active = 0
        self.max_active = 0

    def with_exec(self, command):
        self.commands.append(command)
        return self

    def directory(self, path):
        return self

    async def entries(self):
        return self.chunk_names

    def file(self, path):
        return FakeExportFile(self, Path(path).name)


class FakeExportFile:
    def __init__(self, container, name):
        self.container = container
        self.name = name

    async def export(self, destination):
        container = self.container
        container.attempts[self.name] = container.attempts.get(self.name, 0) + 1
        container.active += 1
        container.max_active = max(container.max_active, container.active)
        try:
            await asyncio.sleep({"chunk_0000": 0.02, "chunk_0001": 0.01, "chunk_0002": 0.03}[self.name])
            if self.name in container.persistent_failures:
                raise dagger_pipeline.dagger.TransportError("persistent export failure")
            if self.name in container.transient_failures and container.attempts[self.name] == 1:
                raise dagger_pipeline.dagger.TransportError("transient export failure")
            Path(destination).write_bytes(self.name.encode())
        finally:
            container.active -= 1


def _export_bytes(contents):
    async def export(destination):
        output = Path(destination)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(contents)

    return export


def _connected_client(client):
    connection = mock.MagicMock()
    connection.__aenter__ = mock.AsyncMock(return_value=client)
    connection.__aexit__ = mock.AsyncMock(return_value=None)
    return connection


def test_arm64_and_wsl_accept_profiles():
    functions = (
        dagger_pipeline_arm64.build_arch_cosmic_arm64,
        dagger_pipeline_arm64.build_iso,
        dagger_pipeline_wsl.build_wsl_rootfs,
    )
    for function in functions:
        assert "profile" in inspect.signature(function).parameters


@pytest.mark.parametrize(
    ("extreme", "environment_prefix"),
    [(False, ""), (True, "XZ_OPT='-T16 -1' ")],
)
def test_arm64_rootfs_tarball_follows_profile(extreme, environment_prefix):
    client = RecordingClient()
    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch("os.cpu_count", return_value=16),
        mock.patch.object(dagger_pipeline_arm64, "_load_package_list", return_value=[]),
        mock.patch.object(
            dagger_pipeline_arm64.dagger_common,
            "seed_pacman_cache",
            side_effect=lambda container, *args, **kwargs: container,
        ),
        mock.patch.object(
            dagger_pipeline_arm64.dagger_common,
            "save_pacman_cache",
            side_effect=lambda container, *args, **kwargs: container,
        ),
    ):
        profile = performance.PerformanceProfile.from_environment(extreme)
        result = asyncio.run(dagger_pipeline_arm64.build_arch_cosmic_arm64(
            client,
            profile=profile,
        ))

    assert result is client.builder
    assert client.builder.commands[-1] == [
        "bash",
        "-c",
        "mkdir -p /var/tmp/regicide-root && "
        f"{environment_prefix}tar -cpJf /var/tmp/regicide-arch.tar.xz "
        "--exclude=/dev --exclude=/proc --exclude=/sys --exclude=/run "
        "--exclude=/tmp --exclude=/var/tmp --exclude=/src --exclude=/work "
        "--exclude=/regicide-arch.img --exclude=/regicide-arch.qcow2 "
        "--exclude=/regicide-arch.tar --exclude=/regicide-arch.tar.xz /",
    ]


@pytest.mark.parametrize(
    ("extreme", "level", "processors"),
    [(False, "19", None), (True, "1", "16")],
)
def test_arm64_squashfs_arguments_follow_profile(extreme, level, processors):
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("os.cpu_count", return_value=16):
        profile = performance.PerformanceProfile.from_environment(extreme)
        client = RecordingClient()
        result = asyncio.run(dagger_pipeline_arm64.build_iso(
            client,
            object(),
            profile=profile,
        ))

    assert result is client.builder
    command = next(command for command in client.builder.commands if command[0] == "mksquashfs")
    expected = [
        "mksquashfs", "/tmp/rootfs", "/tmp/regicide-arch.img",
        "-comp", "zstd", "-Xcompression-level", level,
    ]
    if processors is not None:
        expected.extend(["-processors", processors])
    assert command == expected


@pytest.mark.parametrize(
    ("extreme", "environment_prefix"),
    [(False, ""), (True, "GZIP=-1 ")],
)
def test_wsl_rootfs_tarball_follows_profile(extreme, environment_prefix):
    container = RecordingContainer()
    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch("os.cpu_count", return_value=16),
        mock.patch.object(
            dagger_pipeline_wsl.dagger_common,
            "project_source_directory",
            return_value=object(),
        ),
        mock.patch.object(
            dagger_pipeline_wsl.dagger_common,
            "arch_base_container",
            return_value=container,
        ),
        mock.patch.object(
            dagger_pipeline_wsl.dagger_common,
            "install_packages",
            return_value=container,
        ),
        mock.patch.object(
            dagger_pipeline_wsl.dagger_common,
            "run_post_install",
            return_value=container,
        ),
    ):
        profile = performance.PerformanceProfile.from_environment(extreme)
        result = asyncio.run(dagger_pipeline_wsl.build_wsl_rootfs(
            object(),
            profile=profile,
        ))

    assert result is container
    command = container.commands[-1]
    assert command[:2] == ["bash", "-c"]
    assert f"&& {environment_prefix}tar -czpf /var/tmp/regicide-arch-wsl.tar.gz" in command[2]


def test_arm64_main_constructs_and_forwards_extreme_profile(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    client = object()
    connection = _connected_client(client)
    tarball = mock.Mock()
    tarball.export = _export_bytes(b"rootfs")
    build_container = mock.Mock()
    build_container.file.return_value = tarball
    iso_image = mock.Mock()
    iso_image.export = _export_bytes(b"squashfs")
    build_rootfs = mock.AsyncMock(return_value=build_container)
    build_iso = mock.AsyncMock(return_value=iso_image)

    async def build_qcow2(**kwargs):
        kwargs["output_path"].write_bytes(b"qcow2")

    qcow2_builder = mock.AsyncMock(side_effect=build_qcow2)
    qcow2_path = tmp_path / "regicide-arm64.qcow2"
    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch("os.cpu_count", return_value=16),
        mock.patch.object(sys, "argv", [
            "dagger_pipeline_arm64.py",
            "--extreme",
            "--qcow2",
            "--qcow2-output",
            str(qcow2_path),
        ]),
        mock.patch.object(dagger_pipeline_arm64.dagger, "Connection", return_value=connection),
        mock.patch.object(dagger_pipeline_arm64, "build_arch_cosmic_arm64", build_rootfs),
        mock.patch.object(dagger_pipeline_arm64, "build_iso", build_iso),
        mock.patch.object(dagger_pipeline_arm64, "build_qcow2_locally", qcow2_builder),
    ):
        asyncio.run(dagger_pipeline_arm64.main())

    rootfs_profile = build_rootfs.await_args.kwargs["profile"]
    iso_profile = build_iso.await_args.kwargs["profile"]
    assert rootfs_profile.extreme is True
    assert iso_profile is rootfs_profile
    assert build_rootfs.await_args.kwargs["defer_flatpaks"] is True

    out_dir = tmp_path / "build-system" / "arch" / "output"
    metrics_path = out_dir / performance.METRICS_FILENAMES["arm64"]
    payload = json.loads(metrics_path.read_text())
    assert payload["stages_seconds"].keys() == {"rootfs", "squashfs", "qcow2"}
    assert payload["artifacts_bytes"] == {
        "rootfs_tarball": 6,
        "squashfs": 8,
        "qcow2": 5,
    }
    assert f"Build metrics: {Path('build-system/arch/output') / metrics_path.name}" in capsys.readouterr().out


def test_wsl_main_constructs_and_forwards_extreme_profile(tmp_path, capsys):
    client = object()
    connection = _connected_client(client)
    tarball = mock.Mock()
    tarball.export = _export_bytes(b"wsl-rootfs")
    container = mock.Mock()
    container.file.return_value = tarball
    build_rootfs = mock.AsyncMock(return_value=container)

    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch("os.cpu_count", return_value=16),
        mock.patch.object(sys, "argv", ["dagger_pipeline_wsl.py", "--extreme"]),
        mock.patch.object(dagger_pipeline_wsl, "__file__", str(tmp_path / "build-system" / "dagger_pipeline_wsl.py")),
        mock.patch.object(dagger_pipeline_wsl.dagger, "Connection", return_value=connection),
        mock.patch.object(dagger_pipeline_wsl, "build_wsl_rootfs", build_rootfs),
    ):
        asyncio.run(dagger_pipeline_wsl.main())

    profile = build_rootfs.await_args.kwargs["profile"]
    assert profile.extreme is True
    assert build_rootfs.await_args.kwargs["defer_flatpaks"] is True

    out_dir = tmp_path / "build-system" / "arch" / "output"
    metrics_path = out_dir / performance.METRICS_FILENAMES["wsl"]
    payload = json.loads(metrics_path.read_text())
    assert payload["stages_seconds"].keys() == {"rootfs"}
    assert payload["artifacts_bytes"] == {"wsl_rootfs": 10}
    assert f"Build metrics: {metrics_path}" in capsys.readouterr().out


def test_wsl_failed_export_does_not_write_success_metrics(tmp_path, capsys):
    connection = _connected_client(object())
    tarball = mock.Mock()
    tarball.export = mock.AsyncMock(side_effect=RuntimeError("export failed"))
    container = mock.Mock()
    container.file.return_value = tarball

    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch.object(sys, "argv", ["dagger_pipeline_wsl.py"]),
        mock.patch.object(dagger_pipeline_wsl, "__file__", str(tmp_path / "build-system" / "dagger_pipeline_wsl.py")),
        mock.patch.object(dagger_pipeline_wsl.dagger, "Connection", return_value=connection),
        mock.patch.object(
            dagger_pipeline_wsl,
            "build_wsl_rootfs",
            mock.AsyncMock(return_value=container),
        ),
    ):
        with pytest.raises(RuntimeError, match="export failed"):
            asyncio.run(dagger_pipeline_wsl.main())

    out_dir = tmp_path / "build-system" / "arch" / "output"
    assert not (out_dir / performance.METRICS_FILENAMES["wsl"]).exists()
    output = capsys.readouterr().out
    assert "Output:" not in output
    assert "Build metrics:" not in output


def test_x86_main_registers_all_stages_and_artifacts(tmp_path, capsys):
    client = mock.MagicMock()
    connection = _connected_client(client)
    build_container = mock.Mock()
    build_container.file.return_value = mock.Mock()
    build_rootfs = mock.AsyncMock(return_value=build_container)
    build_iso = mock.AsyncMock(return_value=mock.Mock())
    live_iso = mock.Mock()
    live_iso.export = _export_bytes(b"iso")
    build_live_iso = mock.AsyncMock(return_value=live_iso)

    async def export_chunks(container, container_tar_path, local_path, export_jobs):
        output = Path(local_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        contents = b"rootfs" if container_tar_path.endswith(".tar.xz") else b"squashfs"
        output.write_bytes(contents)
        return output

    chunked_export = mock.AsyncMock(side_effect=export_chunks)

    async def build_qcow2(**kwargs):
        kwargs["output_path"].write_bytes(b"qcow2")

    qcow2_builder = mock.AsyncMock(side_effect=build_qcow2)
    qcow2_path = tmp_path / "regicide-x86.qcow2"
    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch("os.cpu_count", return_value=16),
        mock.patch.object(sys, "argv", [
            "dagger_pipeline.py",
            "--extreme",
            "--iso",
            "--qcow2",
            "--qcow2-output",
            str(qcow2_path),
        ]),
        mock.patch.object(dagger_pipeline, "__file__", str(tmp_path / "build-system" / "dagger_pipeline.py")),
        mock.patch.object(dagger_pipeline.dagger, "Connection", return_value=connection),
        mock.patch.object(dagger_pipeline, "_check_container_runtime"),
        mock.patch.object(dagger_pipeline, "_stop_dagger_engine"),
        # Stub the supply-chain release engine: it shells out to
        # stage7b-supply-chain.sh, which needs real artifacts/tooling that
        # are absent in a unit-test run.
        mock.patch.object(dagger_pipeline.subprocess, "run"),
        mock.patch.object(dagger_pipeline, "build_arch_cosmic", build_rootfs),
        mock.patch.object(dagger_pipeline, "build_iso", build_iso),
        mock.patch.object(dagger_pipeline, "build_live_iso", build_live_iso),
        mock.patch.object(dagger_pipeline, "export_tarball_in_chunks", chunked_export),
        mock.patch.object(dagger_pipeline, "build_qcow2_locally", qcow2_builder),
    ):
        asyncio.run(dagger_pipeline.main())

    out_dir = tmp_path / "build-system" / "arch" / "output"
    metrics_path = out_dir / performance.METRICS_FILENAMES["x86_64"]
    metrics_text = metrics_path.read_text()
    payload = json.loads(metrics_text)
    assert payload["profile"] == "extreme"
    assert payload["build_jobs"] == 16
    assert payload["export_jobs"] == 4
    assert payload["stages_seconds"].keys() == {"rootfs", "squashfs", "iso", "qcow2", "supply-chain"}
    assert payload["artifacts_bytes"] == {
        "rootfs_tarball": 6,
        "squashfs": 8,
        "live_iso": 3,
        "qcow2": 5,
    }
    assert str(tmp_path) not in metrics_text
    assert f"Build metrics: {metrics_path}" in capsys.readouterr().out


def test_x86_failed_export_does_not_write_success_metrics(tmp_path, capsys):
    connection = _connected_client(mock.MagicMock())
    build_container = mock.Mock()
    build_container.file.return_value = mock.Mock()
    build_iso = mock.AsyncMock()

    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch.object(sys, "argv", ["dagger_pipeline.py"]),
        mock.patch.object(dagger_pipeline, "__file__", str(tmp_path / "build-system" / "dagger_pipeline.py")),
        mock.patch.object(dagger_pipeline.dagger, "Connection", return_value=connection),
        mock.patch.object(dagger_pipeline, "_check_container_runtime"),
        mock.patch.object(
            dagger_pipeline,
            "build_arch_cosmic",
            mock.AsyncMock(return_value=build_container),
        ),
        mock.patch.object(dagger_pipeline, "build_iso", build_iso),
        mock.patch.object(
            dagger_pipeline,
            "export_tarball_in_chunks",
            mock.AsyncMock(side_effect=RuntimeError("export failed")),
        ),
    ):
        with pytest.raises(RuntimeError, match="export failed"):
            asyncio.run(dagger_pipeline.main())

    out_dir = tmp_path / "build-system" / "arch" / "output"
    assert not (out_dir / performance.METRICS_FILENAMES["x86_64"]).exists()
    output = capsys.readouterr().out
    assert "Output:" not in output
    assert "Build metrics:" not in output
    build_iso.assert_not_awaited()


def test_arm64_failed_export_does_not_write_success_metrics(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    connection = _connected_client(object())
    tarball = mock.Mock()
    tarball.export = mock.AsyncMock(side_effect=RuntimeError("export failed"))
    build_container = mock.Mock()
    build_container.file.return_value = tarball
    build_iso = mock.AsyncMock()

    with (
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch.object(sys, "argv", ["dagger_pipeline_arm64.py"]),
        mock.patch.object(dagger_pipeline_arm64.dagger, "Connection", return_value=connection),
        mock.patch.object(
            dagger_pipeline_arm64,
            "build_arch_cosmic_arm64",
            mock.AsyncMock(return_value=build_container),
        ),
        mock.patch.object(dagger_pipeline_arm64, "build_iso", build_iso),
    ):
        with pytest.raises(RuntimeError, match="export failed"):
            asyncio.run(dagger_pipeline_arm64.main())

    out_dir = tmp_path / "build-system" / "arch" / "output"
    assert not (out_dir / performance.METRICS_FILENAMES["arm64"]).exists()
    output = capsys.readouterr().out
    assert "Output:" not in output
    assert "Build metrics:" not in output
    build_iso.assert_not_awaited()


def test_arch_base_syncs_pacman_before_installing_base_devel():
    client = RecordingClient()

    dagger_common.arch_base_container(client, enable_nvidia=True)

    commands = client.builder.commands
    sync_index = next(i for i, c in enumerate(commands) if c[0] == "bash" and "pacman -Syu --noconfirm archlinux-keyring" in c[2])
    install_index = next(i for i, c in enumerate(commands) if c[0] == "bash" and "pacman -S --noconfirm base-devel" in c[2])
    assert sync_index < install_index


def test_arch_base_fully_upgrades_pinned_base_image():
    client = RecordingClient()

    dagger_common.arch_base_container(client)

    assert any(
        c[0] == "bash" and "pacman -Syu --noconfirm archlinux-keyring" in c[2]
        for c in client.builder.commands
    )


def test_arch_base_honours_build_jobs():
    client = RecordingClient()

    with mock.patch.dict(os.environ, {"REGICIDE_BUILD_JOBS": "7"}, clear=True):
        dagger_common.arch_base_container(client)

    assert client.builder.environment["MAKEFLAGS"] == "-j7"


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
    assert len(set(performance.METRICS_FILENAMES.values())) == 4
    assert performance.METRICS_FILENAMES == {
        "x86_64": "regicide-build-metrics.json",
        "arm64": "regicide-build-metrics-arm64.json",
        "arm64-ext4": "regicide-build-metrics-arm64-ext4.json",
        "wsl": "regicide-build-metrics-wsl.json",
    }


def test_parallel_export_is_bounded_and_ordered(tmp_path):
    container = FakeExportContainer()
    output = tmp_path / "artifact.img"

    result = asyncio.run(dagger_pipeline.export_tarball_in_chunks(
        container,
        "/tmp/artifact.img",
        output,
        export_jobs=3,
    ))

    assert result == output.resolve()
    assert container.max_active == 3
    assert output.read_bytes() == b"".join(name.encode() for name in sorted(container.chunk_names))
    assert not list(tmp_path.glob("chunk_*"))


def test_default_export_is_sequential(tmp_path):
    container = FakeExportContainer()
    output = tmp_path / "artifact.img"

    asyncio.run(dagger_pipeline.export_tarball_in_chunks(container, "/tmp/artifact.img", output))

    assert container.max_active == 1
    assert output.read_bytes() == b"".join(name.encode() for name in sorted(container.chunk_names))
    assert not list(tmp_path.glob("chunk_*"))


def test_export_split_uses_busybox_compatible_options(tmp_path):
    container = FakeExportContainer()

    asyncio.run(dagger_pipeline.export_tarball_in_chunks(
        container,
        "/tmp/artifact.img",
        tmp_path / "artifact.img",
    ))

    split_command = container.commands[0][2]
    assert "split -b 2147483648 -a 4 /tmp/artifact.img" in split_command
    assert " -d " not in split_command


def test_export_retries_and_cleans_failures(tmp_path):
    transient_container = FakeExportContainer(transient_failures={"chunk_0000"})
    transient_output = tmp_path / "transient.img"
    with mock.patch("asyncio.sleep", new=mock.AsyncMock()):
        asyncio.run(dagger_pipeline.export_tarball_in_chunks(
            transient_container,
            "/tmp/artifact.img",
            transient_output,
            export_jobs=3,
        ))
    assert transient_container.attempts["chunk_0000"] == 2
    assert transient_output.exists()
    assert not list(tmp_path.glob("chunk_*"))

    persistent_container = FakeExportContainer(persistent_failures={"chunk_0000"})
    persistent_output = tmp_path / "persistent.img"
    with mock.patch("asyncio.sleep", new=mock.AsyncMock()):
        with pytest.raises(ExceptionGroup) as exc_info:
            asyncio.run(dagger_pipeline.export_tarball_in_chunks(
                persistent_container,
                "/tmp/artifact.img",
                persistent_output,
                export_jobs=3,
            ))
    assert len(exc_info.value.exceptions) == 1
    assert isinstance(exc_info.value.exceptions[0], dagger_pipeline.dagger.TransportError)
    assert "persistent export failure" in str(exc_info.value.exceptions[0])
    assert persistent_container.attempts["chunk_0000"] == dagger_pipeline._CHUNK_RETRIES
    assert not persistent_output.exists()
    assert not list(tmp_path.glob("chunk_*"))


@pytest.mark.parametrize("export_jobs", [0, 5])
def test_export_jobs_validation(tmp_path, export_jobs):
    with pytest.raises(ValueError, match="^export_jobs must be between 1 and 4$"):
        asyncio.run(dagger_pipeline.export_tarball_in_chunks(
            FakeExportContainer(),
            "/tmp/artifact.img",
            tmp_path / "artifact.img",
            export_jobs=export_jobs,
        ))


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

#!/usr/bin/env python3
"""RegicideOSArch ARM64 Ext4 Build Pipeline.

Produces a kwroot-labelled ext4 image (regicide-arch-arm64.ext4) from the same
Arch Linux ARM rootfs as the SquashFS/QCOW2 pipeline, intended for unkernel's
`--distro` flag (Linux on WASM: ext2/ext3/ext4/erofs only).
"""

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

import dagger

import dagger_common
import performance
from dagger_pipeline_arm64 import build_arch_cosmic_arm64, _assert_output_not_in_use


async def build_ext4(
    client: dagger.Client,
    tarball: dagger.File,
    profile: performance.PerformanceProfile | None = None,
    size: str = "20G",
) -> dagger.File:
    """Create a kwroot-labelled ext4 image from a stage4 rootfs tarball.

    The image is created inside a throwaway alpine builder (same pattern as
    the SquashFS step in dagger_pipeline_arm64.py). mkfs.ext4's -d option
    populates the image from the extracted rootfs.
    """

    if profile is None:
        profile = performance.PerformanceProfile.from_environment(False)
    builder = (
        client.container()
        .from_("alpine:latest@sha256:28bd5fe8b56d1bd048e5babf5b10710ebe0bae67db86916198a6eec434943f8b")
    )

    # Seed/save the apk cache so the package install is content-cacheable.
    builder = dagger_common.seed_apk_cache(builder, client)
    builder = builder.with_exec(["apk", "add", "e2fsprogs", "tar", "xz"])
    builder = dagger_common.save_apk_cache(builder, client)

    builder = (
        builder
        .with_file("/tmp/regicide-arch.tar.xz", tarball)
        .with_exec(["mkdir", "-p", "/tmp/rootfs"])
        .with_exec([
            "tar", "-C", "/tmp/rootfs", "-xpJf", "/tmp/regicide-arch.tar.xz",
        ])
        .with_env_variable("EXT4_SIZE", size)
        .with_exec([
            "sh", "-c",
            'truncate -s "$EXT4_SIZE" /tmp/regicide-arch.ext4 && '
            'mkfs.ext4 -q -F -L kwroot -d /tmp/rootfs /tmp/regicide-arch.ext4',
        ])
    )

    return builder.file("/tmp/regicide-arch.ext4")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a kwroot-labelled ext4 image of the RegicideOSArch ARM64 rootfs (for unkernel --distro)."
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="Use plain Dagger progress output (useful for logs and CI)",
    )
    parser.add_argument(
        "--ext4-size",
        default="20G",
        help="Nominal output size for the ext4 image, e.g. 16G (default: 20G)",
    )
    parser.add_argument(
        "--ext4-output",
        default="build-system/arch/output/regicide-arch-arm64.ext4",
        help="Output path for the ext4 image",
    )
    parser.add_argument(
        "--no-defer-flatpaks",
        dest="defer_flatpaks",
        action="store_false",
        default=True,
        help="Install all Flatpak apps during the image build instead of on first boot",
    )
    performance.add_performance_arguments(parser)
    args = parser.parse_args()

    if not re.fullmatch(r"[1-9][0-9]*[GM]", args.ext4_size):
        parser.error("--ext4-size must look like '20G' or '512M'")

    profile = performance.PerformanceProfile.from_environment(args.extreme)

    if args.plain:
        os.environ["DAGGER_PROGRESS"] = "plain"

    config = dagger.Config(log_output=sys.stdout)
    async with dagger.Connection(config) as client:
        out_dir = Path("build-system/arch/output")
        metrics = performance.BuildMetrics(
            profile,
            out_dir / performance.METRICS_FILENAMES["arm64-ext4"],
        )

        # Guard: refuse to overwrite any output that a process is holding
        # open (e.g. a process mounting the image).
        ext4_target = Path(args.ext4_output).resolve()
        _assert_output_not_in_use(ext4_target, "ext4 output")

        with metrics.stage("rootfs"):
            print("Building RegicideOSArch ARM64 COSMIC rootfs...")
            build_container = await build_arch_cosmic_arm64(
                client,
                defer_flatpaks=args.defer_flatpaks,
                profile=profile,
            )
            tarball = build_container.file("/var/tmp/regicide-arch.tar.xz")

        with metrics.stage("ext4"):
            print("Creating kwroot-labelled ext4 image...")
            ext4_file = await build_ext4(
                client, tarball, profile=profile, size=args.ext4_size
            )
            await ext4_file.export(str(ext4_target))
            print(f"Output: {ext4_target}")

        metrics.record_artifact("ext4", ext4_target)
        metrics.write()
        print(f"Build metrics: {out_dir / performance.METRICS_FILENAMES['arm64-ext4']}")


if __name__ == "__main__":
    asyncio.run(main())

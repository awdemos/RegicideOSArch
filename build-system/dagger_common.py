#!/usr/bin/env python3
"""Shared helpers for RegicideOSArch Dagger pipelines."""

import hashlib
import os
import shlex
from pathlib import Path

import dagger

import performance


# Cache-volume keys used by the seed/save helpers below.  Keeping the names
# stable lets multiple pipeline runs share downloaded packages.
PACMAN_CACHE_NAME = "regicide-arch-pacman"
APK_CACHE_NAME = "regicide-arch-alpine"


def cpu_count() -> int:
    """Return the number of host CPUs to expose to the build container."""
    return os.cpu_count() or 4


def load_package_list(name: str, exclude: set[str] | None = None) -> list[str]:
    """Read a newline-separated package list, skipping blanks and comments."""
    path = Path(__file__).parent / "packages" / f"{name}.txt"
    with path.open("r", encoding="utf-8") as f:
        packages = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    if exclude:
        packages = [p for p in packages if p not in exclude]
    return packages


def init_packages(init: str = "systemd") -> list[str]:
    """Extra packages the selected init system needs beyond the base list.

    Arch ships systemd through the `base` meta-package, so the OpenRC variant
    needs an explicit package: openrc. Returns an empty list for systemd, which
    base already provides.
    """
    if init == "openrc":
        return load_package_list("init-openrc")
    if init == "systemd":
        return []
    raise ValueError(f"unsupported init system: {init!r} (expected systemd or openrc)")


def remove_packages(
    container: dagger.Container,
    package: str,
    only_if: bool = True,
) -> dagger.Container:
    """Remove a package from the container, when requested.

    Used to drop systemd from an OpenRC image. pacman refuses to remove a
    package that is required by an installed package, so this runs with
    -Rs (recursive) and tolerates failure only when the package is genuinely
    absent; a real refusal must fail the build rather than ship two inits.
    """
    if not only_if:
        return container
    return container.with_exec(
        [
            "bash", "-c",
            f"set -e; "
            f"if pacman -Qi {package} >/dev/null 2>&1; then "
            f"  pacman -Rns --noconfirm {package} || {{ "
            f"    echo 'ERROR: could not remove {package}; refusing to ship two init systems' >&2; exit 1; "
            f"  }}; "
            f"else "
            f"  echo '{package} not installed; nothing to remove'; "
            f"fi",
        ]
    )


def project_source_directory(client: dagger.Client) -> dagger.Directory:
    """Return the project source directory with build artifacts excluded."""
    # Resolve relative to this file so the pipeline works regardless of CWD.
    project_root = Path(__file__).resolve().parent.parent
    return client.host().directory(
        str(project_root),
        exclude=[
            ".git/",
            "build-system/arch/output/",
            "target/",
            "*.img",
            "*.tar.xz",
            "*.tar.gz",
            "*.tar",
            "*.qcow2",
            "*.vdi",
            "*.raw",
            "*.log",
            ".serena/",
            ".env",
            ".env.*",
            ".venv/",
            ".pytest_cache/",
            ".worktrees/",
            "__pycache__/",
            "*.egg-info/",
            "logs/",
            "tmp-guestfish/",
        ],
    )


def _seed_cache(
    container: dagger.Container,
    client: dagger.Client,
    cache_name: str,
    mount_path: str,
    target_path: str,
) -> dagger.Container:
    """Copy cached files from a cache volume into the container overlay.

    Dagger >=0.21 does not cache execs that have a cache mount attached.  By
    seeding the target directory from a cache volume and then detaching it, the
    heavy package-manager operations become content-cacheable while still
    reusing previously downloaded artifacts.
    """
    cache = client.cache_volume(cache_name)
    return (
        container
        .with_mounted_cache(mount_path, cache)
        .with_exec(["mkdir", "-p", target_path, mount_path])
        .with_exec(
            [
                "sh",
                "-c",
                f"cp -au {mount_path}/. {target_path}/ 2>/dev/null || true",
            ]
        )
        .without_mount(mount_path)
    )


def _save_cache(
    container: dagger.Container,
    client: dagger.Client,
    cache_name: str,
    mount_path: str,
    source_path: str,
) -> dagger.Container:
    """Persist files from the container overlay back to a cache volume."""
    cache = client.cache_volume(cache_name)
    return (
        container
        .with_mounted_cache(mount_path, cache)
        .with_exec(["mkdir", "-p", mount_path])
        .with_exec(
            [
                "sh",
                "-c",
                f"cp -au {source_path}/. {mount_path}/ 2>/dev/null || true",
            ]
        )
        .without_mount(mount_path)
    )


def seed_pacman_cache(
    container: dagger.Container,
    client: dagger.Client,
    cache_name: str | None = None,
) -> dagger.Container:
    """Seed /var/cache/pacman/pkg from the persistent pacman cache volume."""
    return _seed_cache(
        container,
        client,
        cache_name or PACMAN_CACHE_NAME,
        "/cache/pacman/pkg",
        "/var/cache/pacman/pkg",
    )


def save_pacman_cache(
    container: dagger.Container,
    client: dagger.Client,
    cache_name: str | None = None,
) -> dagger.Container:
    """Persist /var/cache/pacman/pkg back to the pacman cache volume."""
    return _save_cache(
        container,
        client,
        cache_name or PACMAN_CACHE_NAME,
        "/cache/pacman/pkg",
        "/var/cache/pacman/pkg",
    )


def seed_apk_cache(
    container: dagger.Container,
    client: dagger.Client,
    cache_name: str | None = None,
) -> dagger.Container:
    """Seed /var/cache/apk from the persistent apk cache volume."""
    return _seed_cache(
        container,
        client,
        cache_name or APK_CACHE_NAME,
        "/cache/apk",
        "/var/cache/apk",
    )


def save_apk_cache(
    container: dagger.Container,
    client: dagger.Client,
    cache_name: str | None = None,
) -> dagger.Container:
    """Persist /var/cache/apk back to the apk cache volume."""
    return _save_cache(
        container,
        client,
        cache_name or APK_CACHE_NAME,
        "/cache/apk",
        "/var/cache/apk",
    )


def arch_base_container(client: dagger.Client, enable_nvidia: bool = True) -> dagger.Container:
    """Return an Arch Linux base container with pacman keyring and mirrors ready.

    The rootfs builder starts from `archlinux:base` (small) and only installs
    `base-devel` when NVIDIA DKMS drivers are enabled, which need a compiler
    and headers. Other packages (post-install, flatpak, etc.) do not need a
    toolchain and run fine on the slim base.

    The pacman package cache is *not* mounted here.  Callers should seed the
    cache before heavy package operations and save it afterwards so Dagger can
    cache the expensive execs.
    """
    jobs = performance.PerformanceProfile.from_environment().build_jobs

    base = (
        client.container()
        .from_("archlinux:base@sha256:9e9da3122b537ad94f22c8c6f89c1e3f253f3a1e22944364a061c75a041705da")
        .with_env_variable("MAKEFLAGS", f"-j{jobs}")
    )

    initialized = (
        base.with_exec([
            "bash", "-c",
            "sed -i 's/^#DisableSandbox/DisableSandbox/' /etc/pacman.conf || true; "
            "grep -q '^DisableSandbox' /etc/pacman.conf || echo 'DisableSandbox' >> /etc/pacman.conf; "
            "sed -i 's/^DownloadUser/#DownloadUser/' /etc/pacman.conf || true",
        ])
        .with_exec(["pacman-key", "--init"])
        .with_exec(["pacman-key", "--populate", "archlinux"])
        .with_exec([
            "bash", "-c",
            "set -e; success=0; "
            "for i in 1 2 3 4 5; do "
            "  echo \"Attempt $i: upgrading archlinux-keyring...\"; "
            "  if pacman -Syu --noconfirm archlinux-keyring; then success=1; break; fi; "
            "  echo \"Attempt $i failed; waiting 15s before retry...\"; sleep 15; "
            "done; "
            "if [[ $success -ne 1 ]]; then echo 'All archlinux-keyring upgrade attempts failed' >&2; exit 1; fi",
        ])
    )

    if enable_nvidia:
        initialized = initialized.with_exec([
            "bash", "-c",
            "set -e; success=0; "
            "for i in 1 2 3 4 5; do "
            "  echo \"Attempt $i: installing base-devel...\"; "
            "  if pacman -S --noconfirm base-devel; then success=1; break; fi; "
            "  echo \"Attempt $i failed; waiting 15s before retry...\"; sleep 15; "
            "done; "
            "if [[ $success -ne 1 ]]; then echo 'All base-devel install attempts failed' >&2; exit 1; fi",
        ])

    return initialized.with_exec([
        "bash", "-c",
        "pacman -S --noconfirm reflector || true; "
        "reflector --latest 20 --protocol https --sort rate --save /etc/pacman.d/mirrorlist || true; "
        "sleep 5; "
        "sed -i 's/^#DisableDownloadTimeout/DisableDownloadTimeout/' /etc/pacman.conf || true; "
        "grep -q '^DisableDownloadTimeout' /etc/pacman.conf || echo 'DisableDownloadTimeout' >> /etc/pacman.conf; "
        "cat >> /etc/pacman.conf <<'EOF'\n"
        "NoExtract = usr/share/doc/*\n"
        "NoExtract = usr/share/man/*\n"
        "NoExtract = usr/share/info/*\n"
        "NoExtract = usr/share/help/*\n"
        "NoExtract = usr/share/gtk-doc/html/*\n"
        "EOF",
    ])

def install_packages(
    container: dagger.Container,
    package_profile: str,
    exclude: set[str] | None = None,
) -> dagger.Container:
    """Install packages from a named package list with retry logic."""
    packages = load_package_list(package_profile, exclude=exclude)
    package_list = " ".join(packages)
    return container.with_exec(
        [
            "bash", "-c",
            "set -e; success=0; "
            "for i in 1 2 3 4 5; do "
            "  echo \"Attempt $i: installing packages...\"; "
            f"  if pacman -S --needed --noconfirm --disable-download-timeout {package_list}; then "
            "    success=1; break; "
            "  fi; "
            "  echo \"Attempt $i failed; waiting 15s before retry...\"; "
            "  sleep 15; "
            "done; "
            "if [[ $success -ne 1 ]]; then echo 'All package install attempts failed' >&2; exit 1; fi",
        ]
    )


def run_post_install(
    container: dagger.Container,
    src: dagger.Directory,
    script_name: str,
    env: dict[str, str],
) -> dagger.Container:
    """Run a post-install orchestrator script inside the container."""
    env_list = " ".join(f'{k}={v}' for k, v in env.items())
    return (
        container.with_directory("/src", src)
        .with_exec(["cp", "-r", "/src/build-system/arch", "/tmp/regicide-arch-build"])
        .with_exec(
            [
                "bash", "-c",
                f"{env_list} SRC_DIR=/src bash /tmp/regicide-arch-build/{script_name}",
            ]
        )
    )


def _stage_repo_inputs(stage: str) -> list[tuple[str, str]]:
    """Return (host path, mount path) pairs of repo assets a stage needs.

    Directories are mounted as directories; files are mounted as files.
    Stages that read repo-owned assets must mount only those inputs instead
    of the whole project tree, so an unrelated README/docs edit does not
    invalidate every stage's cache.
    """
    return {
        "25-regicide-update.sh": [
            ("src", "/src/src"),
            ("pyproject.toml", "/src/pyproject.toml"),
            ("data/regicide-rollback-apply.service", "/src/data/regicide-rollback-apply.service"),
            ("build-system/arch/seed-overlays.sh", "/src/build-system/arch/seed-overlays.sh"),
        ],
        "56-ai-workforce.sh": [("ai-workforce", "/src/ai-workforce")],
        "79-wallpapers.sh": [
            ("build-system/arch/wallpapers", "/src/build-system/arch/wallpapers"),
        ],
    }.get(stage, [])


# Stages that source ../init-common.sh (the init axis) need it staged as a
# sibling of /tmp/stages/, because the stage script computes SCRIPT_DIR from
# its own path and the Dagger container never sees the repo tree.
_INIT_COMMON_SOURCERS = {
    "00-initramfs.sh",
    "40-services.sh",
    "65-firstboot.sh",
}


def _stage_init_common(container: dagger.Container, stage: str) -> dagger.Container:
    if stage in _INIT_COMMON_SOURCERS:
        init_common = (
            Path(__file__).resolve().parent / "arch" / "init-common.sh"
        )
        return container.with_new_file(
            "/tmp/init-common.sh",
            init_common.read_text(encoding="utf-8"),
            permissions=0o644,
        )
    return container


def run_post_install_stages(
    container: dagger.Container,
    client: dagger.Client,
    src: dagger.Directory,
    stages: list[str],
    env: dict[str, str],
) -> dagger.Container:
    """Run each numbered post-install stage as its own Dagger-cacheable step.

    Each stage becomes a separate `with_exec`, so a re-run after a failure
    resumes from the first stage whose Dagger cache key misses instead of
    re-running the whole orchestrator.

    Each stage script is embedded via `with_new_file`, so its cache key tracks
    its content without depending on unrelated tree files. Stages that read
    repo-owned assets mount only those inputs.
    """
    # regicideDB is toggled individually so toggling it never invalidates the
    # cache of the other post-install stages. It mounts a prebuilt binary dir
    # (amd64 only) when REGICIDE_INCLUDE_REGICIDEDB=1 and REGICIDEDB_BIN_DIR
    # is set; otherwise the stage self-skips with a loud warning.
    regidicedb_include = env.pop(
        "REGICIDE_INCLUDE_REGICIDEDB", os.environ.get("REGICIDE_INCLUDE_REGICIDEDB", "1")
    )
    regidicedb_bin_dir = env.pop(
        "REGICIDEDB_BIN_DIR", os.environ.get("REGICIDEDB_BIN_DIR", "")
    )
    env_list = " ".join(f'{k}={v}' for k, v in env.items())
    stage_dir = Path(__file__).resolve().parent / "arch" / "post-install.d"
    repo_root = Path(__file__).resolve().parent.parent
    for stage in stages:
        stage_file = stage_dir / stage
        if not stage_file.exists():
            raise FileNotFoundError(f"post-install stage not found: {stage_file}")
        stage_content = stage_file.read_text(encoding="utf-8")
        stage_container = container.with_new_file(
            f"/tmp/stages/{stage}", stage_content, permissions=0o755
        )
        stage_container = _stage_init_common(stage_container, stage)
        stage_env = env_list
        if stage == "26-regicidedb.sh":
            stage_env = f"{env_list} REGICIDE_INCLUDE_REGICIDEDB={regidicedb_include}"
            if regidicedb_include == "1" and regidicedb_bin_dir:
                stage_container = stage_container.with_directory(
                    "/opt/regicidedb-bin", client.host().directory(regidicedb_bin_dir)
                )
                stage_env = (
                    f"{stage_env} REGICIDEDB_BIN_DIR=/opt/regicidedb-bin"
                )
            else:
                stage_env = f"{stage_env} REGICIDEDB_BIN_DIR="
        for host_rel, mount_path in _stage_repo_inputs(stage):
            host_path = repo_root / host_rel
            if host_path.is_dir():
                stage_container = stage_container.with_directory(
                    mount_path, client.host().directory(str(host_path))
                )
            else:
                stage_container = stage_container.with_file(
                    mount_path, client.host().file(str(host_path))
                )
        stage_container = stage_container.with_exec(
            [
                "bash", "-c",
                f"{stage_env} SRC_DIR=/src bash /tmp/stages/{stage}",
            ]
        )
        container = stage_container
    return container


def post_install_stage_names() -> list[str]:
    """Return the sorted stage filenames from post-install.d.

    Reads the host checkout (the pipeline owns the path); the directory
    contents are stable for the lifetime of a single dagger run.
    """
    repo_root = Path(__file__).resolve().parent.parent
    stage_dir = repo_root / "build-system" / "arch" / "post-install.d"
    return [p.name for p in sorted(stage_dir.iterdir()) if p.suffix == ".sh" and p.is_file()]


def create_rootfs_tarball(
    container: dagger.Container,
    tarball_name: str,
    compression: str = "xz",
    profile: performance.PerformanceProfile | None = None,
    exclude_pacman_cache: bool = True,
    exclude_gzip_tarball: bool = True,
) -> dagger.Container:
    """Create a compressed rootfs tarball from the container rootfs."""
    rootfs_dir = "/var/tmp/regicide-root"
    tarball_path = f"/var/tmp/{tarball_name}"
    if profile is None:
        profile = performance.PerformanceProfile.from_environment(False)

    if compression == "gzip":
        tar_flags = "-czpf"
    elif compression == "xz":
        tar_flags = "-cpJf"
    else:
        raise ValueError(f"Unsupported compression: {compression}")

    compression_environment = performance.tar_compression_environment(profile, compression)
    environment_prefix = "".join(
        f"{name}={shlex.quote(value)} "
        for name, value in compression_environment.items()
    )
    pacman_cache_excludes = (
        "--exclude=/var/cache/pacman/pkg --exclude=/var/lib/pacman/sync "
        if exclude_pacman_cache
        else ""
    )
    gzip_tarball_exclude = (
        "--exclude=/regicide-arch.tar.gz " if exclude_gzip_tarball else ""
    )

    return container.with_exec(
        [
            "bash", "-c",
            f"mkdir -p {rootfs_dir} && "
            f"{environment_prefix}tar {tar_flags} {tarball_path} "
            "--exclude=/dev --exclude=/proc --exclude=/sys --exclude=/run "
            "--exclude=/tmp --exclude=/var/tmp --exclude=/src --exclude=/work "
            f"{pacman_cache_excludes}"
            "--exclude=/regicide-arch.img --exclude=/regicide-arch.qcow2 "
            "--exclude=/regicide-arch.tar --exclude=/regicide-arch.tar.xz "
            f"{gzip_tarball_exclude}/",
        ]
    )

#!/usr/bin/env python3
"""Helpers for fetching and installing RegicideOSArch release images."""

import contextlib
import hashlib
import http.client
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from regicide_update import common as rc


CACHE_DIR = Path("/var/cache/regicide-image")


def ensure_cache() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _download(url: str, dest: Path, timeout: float = 300) -> None:
    temporary: Path | None = None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=timeout) as response:
            content_length = response.headers.get("Content-Length")
            expected_length: int | None = None
            if content_length is not None:
                try:
                    expected_length = int(content_length)
                except (TypeError, ValueError) as e:
                    raise OSError(f"Invalid Content-Length header: {content_length!r}") from e
                if expected_length < 0:
                    raise OSError(f"Invalid Content-Length header: {content_length!r}")
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=f".{dest.name}.", suffix=".tmp",
                dir=dest.parent, delete=False,
            ) as out:
                temporary = Path(out.name)
                bytes_read = 0
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
                    bytes_read += len(chunk)
                if expected_length is not None and bytes_read != expected_length:
                    raise OSError(
                        f"Content-Length mismatch: expected {expected_length} bytes, "
                        f"received {bytes_read}"
                    )
                out.flush()
                os.fsync(out.fileno())
        os.replace(temporary, dest)
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException, ValueError) as e:
        message = f"Failed to download {url}: {e}"
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as cleanup_error:
                message += f"; failed to remove temporary file {temporary}: {cleanup_error}"
        rc.die(message)


def fetch(url: str) -> Path:
    ensure_cache()
    name = os.path.basename(url)
    if not name:
        rc.die(f"Cannot determine filename from URL: {url}")
    dest = CACHE_DIR / name
    rc.info(f"Downloading {url} ...")
    _download(url, dest, timeout=300)
    return dest


def verify_checksum(image: Path, checksum_url: str | None) -> bool:
    if checksum_url is None:
        rc.warn("No checksum URL provided; skipping verification.")
        return True
    sum_file = CACHE_DIR / f"checksums-{image.name}.sha256"
    rc.info(f"Downloading checksums from {checksum_url} ...")
    _download(checksum_url, sum_file, timeout=60)
    expected: str | None = None
    with open(sum_file) as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) == 2 and parts[1] == image.name:
                expected = parts[0]
    if not expected:
        rc.die(f"No checksum found for {image.name}")
    expected = expected.strip().lower()
    if re.fullmatch(r"[0-9a-f]{64}", expected) is None:
        rc.die(f"Invalid SHA256 digest for {image.name}")
    hasher = hashlib.sha256()
    with open(image, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    if hasher.hexdigest() != expected:
        rc.die(f"Checksum mismatch for {image.name}")
    rc.info("Checksum verified.")
    return True


@contextlib.contextmanager
def _staged_image(source: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="regicide-image-", dir="/var/tmp") as staging:
        staged = Path(staging) / source.name
        with source.open("rb") as source_file:
            descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as staged_file:
                shutil.copyfileobj(source_file, staged_file, length=1024 * 1024)
                staged_file.flush()
                os.fsync(staged_file.fileno())
        yield staged


def verify_sha256(image: Path, expected: str) -> bool:
    """Verify a local image against an expected SHA256 hex digest."""
    normalized = expected.strip().lower()
    if re.fullmatch(r"[0-9a-f]{64}", normalized) is None:
        rc.die(f"Invalid SHA256 digest for {image.name}")
    hasher = hashlib.sha256()
    with open(image, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    if hasher.hexdigest().lower() != normalized:
        rc.die(f"SHA256 mismatch for {image.name}")
    rc.info("SHA256 verified.")
    return True


def install_tarball(image: Path, roots_mount: str, reseed: bool = True) -> None:
    if not rc.is_btrfs(roots_mount):
        rc.die(f"{roots_mount} is not a btrfs filesystem")
    rc.info(f"Extracting {image} into {roots_mount}")
    flags = ["-x", "-p", "-J", "-f"] if str(image).endswith(".xz") else ["-x", "-p", "-f"]
    rc.execute("tar", ["-C", roots_mount, *flags, str(image)])
    if reseed:
        seed_script = os.path.join(
            roots_mount, "usr", "lib", "regicide-update", "seed-overlays.sh"
        )
        if os.path.isfile(seed_script):
            rc.execute("bash", [seed_script, roots_mount, "/overlay"])
    rc.info("Tarball install complete.")

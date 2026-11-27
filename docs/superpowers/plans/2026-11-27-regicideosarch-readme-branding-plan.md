# RegicideOSArch README Branding Rewrite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite `README.md` in the regicideos.com voice with the required section order, every command fence and kept table preserved verbatim, and truthful regicideDB, Dagger, and security framing.

**Architecture:** A structural check is written outside the repository and baselined against the current README before any edit. The README is then replaced wholesale from a complete verbatim block, checked against the baseline again, reviewed against `STATUS.md`, and committed as the only repository change.

**Tech Stack:** Markdown, Python 3 standard library, git.

---

## File Structure

- `/var/home/a/code/RegicideOSArch/README.md`: the only repository file changed. Receives the complete rewrite.
- `/var/home/a/.tmp/opencode/regicideosarch_branding_check.py`: temporary structural and preservation check. Created before the rewrite, run twice, never committed.
- `/var/home/a/.tmp/opencode/regicideosarch_branding_baseline.json`: temporary baseline written by the check. Never committed.
- `/var/home/a/code/RegicideOSArch/STATUS.md`: read only during the manual status-claim review.
- `docs/superpowers/specs/2026-11-27-regicideosarch-readme-branding-design.md`: authority for voice, scope, and success criteria.

The baseline captures 28 command-containing fenced code blocks, 2 markdown tables outside the removed architecture section, and 16 links. The architecture table is excluded by the filter in `collect()`. The directory-layout block has no command language and no command lines, so `is_command_fence()` excludes it. The check compares each baseline block for verbatim presence after the rewrite, not just its count.

### Task 1: Create and baseline the structural check

**Files:**
- Create: `/var/home/a/.tmp/opencode/regicideosarch_branding_check.py` (outside the repository, never committed)
- Create: `/var/home/a/.tmp/opencode/regicideosarch_branding_baseline.json` (outside the repository, never committed)

- [ ] **Step 1: Write the check script**

Run:

````bash
cat > /var/home/a/.tmp/opencode/regicideosarch_branding_check.py <<'PY'
#!/usr/bin/env python3
"""Structural and preservation check for the RegicideOSArch README rewrite."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

README = Path("/var/home/a/code/RegicideOSArch/README.md")
BASELINE = Path("/var/home/a/.tmp/opencode/regicideosarch_branding_baseline.json")

COMMAND_LANGS = {"bash", "sh", "shell", "powershell", "ps1", "console"}
HEADINGS = [
    "# RegicideOSArch",
    "## Why this exists",
    "## One family, one build system",
    "## Security is a practice",
    "## Build",
    "## Operate",
    "## Agents",
    "## Roadmap",
    "## Contributing",
    "## License",
]
REQUIRED_TEXT = [
    "Converge and conquer, on Arch.",
    "regicideDB",
    "Turso",
    "Dagger",
    "STATUS.md",
    "final security review",
    "end-to-end build certification",
    "bare-metal certification",
    "rootless Podman",
    "not a bootable USB image",
    "Default credentials",
    "SHA256",
]
FORBIDDEN_TEXT = [
    "| Component | Technology | Purpose | Status |",
    "### Directory Layout",
    "**Target note**",
    "### Current verification blocker",
    "dagger_pipeline.py                 # Dagger orchestration",
    "unlimited",
    "PostgreSQL",
    "psql",
]
URL_RE = re.compile(r"https?://[^\s`)\]]+")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
FENCE_OPEN_RE = re.compile(r"^(?P<indent> {0,4})(?P<quote>>\s?)?```(?P<lang>\w*)\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$")


def split_fences(text: str) -> list[dict]:
    lines = text.splitlines()
    fences = []
    i = 0
    while i < len(lines):
        match = FENCE_OPEN_RE.match(lines[i])
        if not match:
            i += 1
            continue
        prefix = match.group("indent") + (match.group("quote") or "")
        lang = match.group("lang")
        start = i
        body: list[str] = []
        i += 1
        while i < len(lines) and lines[i].strip() != (prefix + "```").strip():
            line = lines[i]
            body.append(line[len(prefix) :] if prefix and line.startswith(prefix) else line)
            i += 1
        if i == len(lines):
            raise AssertionError(f"unclosed fence at README line {start + 1}")
        fences.append(
            {
                "line": start + 1,
                "end": i + 1,
                "lang": lang,
                "body": "\n".join(body),
                "block": "\n".join(lines[start : i + 1]),
            }
        )
        i += 1
    return fences


def is_command_fence(fence: dict) -> bool:
    if fence["lang"] in COMMAND_LANGS:
        return True
    return bool(
        re.search(
            r"^(sudo |dagger |python |curl |cat |sha256sum |wsl |regicide-|test |pkill |qemu|cp |chmod )",
            fence["body"],
            re.M,
        )
    )


def split_tables(text: str) -> list[dict]:
    lines = text.splitlines()
    tables = []
    i = 0
    while i < len(lines) - 1:
        if "|" in lines[i] and TABLE_SEP_RE.match(lines[i + 1]):
            start = i
            rows = [lines[i], lines[i + 1]]
            i += 2
            while i < len(lines) and lines[i].strip() and "|" in lines[i]:
                rows.append(lines[i])
                i += 1
            tables.append({"line": start + 1, "block": "\n".join(rows)})
        else:
            i += 1
    return tables


def collect(text: str) -> dict:
    fences = [f for f in split_fences(text) if is_command_fence(f)]
    tables = split_tables(text)
    return {
        "command_fences": [f["block"] for f in fences],
        "tables": [
            t["block"]
            for t in tables
            if "| Component | Technology | Purpose | Status |" not in t["block"]
        ],
        "links": sorted(set(URL_RE.findall(text))),
    }


def check(text: str, baseline: dict) -> list[str]:
    problems = []
    lines = text.splitlines()
    fenced_lines = set()
    for fence in split_fences(text):
        fenced_lines.update(range(fence["line"], fence["end"] + 1))

    actual_headings = [
        line.strip()
        for number, line in enumerate(lines, 1)
        if line.startswith("#") and number not in fenced_lines
    ]
    if actual_headings != HEADINGS:
        problems.append(f"heading order: expected {HEADINGS}, got {actual_headings}")

    for needle in REQUIRED_TEXT:
        if needle not in text:
            problems.append(f"missing required text: {needle!r}")

    for needle in FORBIDDEN_TEXT:
        if needle in text:
            problems.append(f"forbidden text present: {needle!r}")

    if EMOJI_RE.search(text):
        problems.append("emoji character present")
    if "\u2014" in text:
        problems.append("em dash present")
    decorators = [number for number, line in enumerate(lines, 1) if line.strip() == "---"]
    if decorators:
        problems.append(f"decorative separator at lines {decorators}")

    current = collect(text)
    for key in ("command_fences", "tables"):
        if len(current[key]) != len(baseline[key]):
            problems.append(
                f"{key} count changed: baseline {len(baseline[key])}, current {len(current[key])}"
            )
        for index, block in enumerate(baseline[key], 1):
            if block not in text:
                problems.append(f"{key}[{index}] not preserved verbatim")

    missing_links = sorted(set(baseline["links"]) - set(current["links"]))
    if missing_links:
        problems.append(f"links missing: {missing_links}")

    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("readme", nargs="?", type=Path, default=README)
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args()
    text = args.readme.read_text(encoding="utf-8")

    if args.write_baseline:
        baseline = collect(text)
        BASELINE.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
        print(
            f"baseline written: {len(baseline['command_fences'])} command fences, "
            f"{len(baseline['tables'])} tables, {len(baseline['links'])} links"
        )
        return

    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    problems = check(text, baseline)
    if problems:
        print(f"FAIL: {len(problems)} structural checks failed")
        for problem in problems:
            print(f" - {problem}")
        raise SystemExit(1)
    current = collect(text)
    print(
        "PASS: headings, voice, links, "
        f"{len(current['command_fences'])} command fences, "
        f"{len(current['tables'])} tables preserved"
    )


if __name__ == "__main__":
    main()
PY
````

Expected: no output. The file exists at `/var/home/a/.tmp/opencode/regicideosarch_branding_check.py`.

- [ ] **Step 2: Capture the baseline before rewriting**

Run:

```bash
python3 /var/home/a/.tmp/opencode/regicideosarch_branding_check.py --write-baseline
```

Expected:

```text
baseline written: 28 command fences, 2 tables, 16 links
```

No repository file has changed.

### Task 2: Confirm the check fails on the current README

**Files:**
- Test: `/var/home/a/.tmp/opencode/regicideosarch_branding_check.py`

- [ ] **Step 1: Run the check against the untouched README**

Run:

```bash
python3 /var/home/a/.tmp/opencode/regicideosarch_branding_check.py
```

Expected: exit code `1` with this output:

```text
FAIL: 15 structural checks failed
 - heading order: expected ['# RegicideOSArch', '## Why this exists', '## One family, one build system', '## Security is a practice', '## Build', '## Operate', '## Agents', '## Roadmap', '## Contributing', '## License'], got ['# 🖥️ RegicideOSArch', '### Arch Linux spin of RegicideOS · COSMIC Desktop · AI-Native experiments', '## 🎯 What is RegicideOSArch?', '## 🏗️ Architecture', '### Directory Layout', '## 📥 Installation / Build', '### Requirements', '### Build from Source', '#### 1. Install Dagger', '#### 2. Build the unencrypted QCOW2 VM image', '#### 3. Try the prebuilt live ISO', '#### 4. Boot the image', '#### 5. Boot the live ISO with VNC', '#### 6. Build options', '#### 7. Image builder environment variables', '## Extreme build performance', '### Current verification blocker', '## 🪟 WSL Build', '### Build the WSL rootfs', '### Import into WSL', '## 🔄 System Maintenance & Updates', '### Package management', '### Snapshot rollback', '### Rootfs update', '## 🤖 AI-Agent Build Procedure', '### A. Build the QCOW2 image', '### B. Boot the generated QCOW2', '## 🗺️ Roadmap', '## 🤝 Contributing', '## 📜 License']
 - missing required text: 'Converge and conquer, on Arch.'
 - missing required text: 'regicideDB'
 - missing required text: 'Turso'
 - missing required text: 'final security review'
 - missing required text: 'end-to-end build certification'
 - missing required text: 'not a bootable USB image'
 - forbidden text present: '| Component | Technology | Purpose | Status |'
 - forbidden text present: '### Directory Layout'
 - forbidden text present: '**Target note**'
 - forbidden text present: '### Current verification blocker'
 - forbidden text present: 'dagger_pipeline.py                 # Dagger orchestration'
 - emoji character present
 - em dash present
 - decorative separator at lines [21, 31, 66, 257, 290, 347, 408, 423, 431, 439]
```

This is the red phase. The failure list confirms the check detects the old headings, the removed sections, the missing new content, emoji, em dashes, and decorative separators.

- [ ] **Step 2: Confirm the repository is still clean**

Run:

```bash
git -C /var/home/a/code/RegicideOSArch status --short -- README.md
```

Expected: no output.

### Task 3: Rewrite README.md from the complete verbatim block

**Files:**
- Modify: `/var/home/a/code/RegicideOSArch/README.md`

- [ ] **Step 1: Replace the entire README with this exact content**

Copy the block below verbatim into `/var/home/a/code/RegicideOSArch/README.md`, replacing all 445 original lines. Every command fence and every table below is identical to the source README. The architecture table, directory-layout block, target note, verification-blocker narrative, emoji headings, em dashes, and decorative separators are gone. Section order is header, Why this exists, One family one build system, Security is a practice, Build, Operate, Agents, Roadmap, Contributing, License.

````markdown
<div align="center">

# RegicideOSArch

Arch Linux spin of RegicideOS. COSMIC Desktop. AI-native experiments.

Converge and conquer, on Arch.

STATUS: Development. The Dagger pipeline builds an Arch-based rootfs, SquashFS live image, and bootable QCOW2 VM image. COSMIC reaches the greeter, the `regicide` user logs in, and Podman, Distrobox, Rio, and NVIDIA open drivers are pre-installed. The ARM64 build is tested on NVIDIA Spark. This is a side project. Gentoo-based [RegicideOS](https://github.com/awdemos/RegicideOS) is primary. See [STATUS.md](STATUS.md).

RELEASE: [RegicideOS v0.0.1](https://github.com/awdemos/RegicideOS/releases/tag/v0.0.1) includes a prebuilt `regicide-arch.iso` live ISO in split chunks with SHA256 checksums.

[![Arch Linux](https://img.shields.io/badge/Arch%20Linux-1793D1?style=for-the-badge&logo=arch-linux&logoColor=white)](https://archlinux.org/)
[![Rust](https://img.shields.io/badge/Rust-000000?style=for-the-badge&logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Linux](https://img.shields.io/badge/Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)](https://kernel.org/)
[![Btrfs](https://img.shields.io/badge/Btrfs-8db600?style=for-the-badge&logo=linux&logoColor=white)](https://btrfs.wiki.kernel.org/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg?style=for-the-badge)](https://www.gnu.org/licenses/gpl-3.0)

</div>

## Why this exists

RegicideOSArch is an Arch Linux variant of [RegicideOS](https://github.com/awdemos/RegicideOS). It keeps the immutable Btrfs root, COSMIC desktop, container-first tooling, and AI-native goals. It uses Arch and `pacman` in place of Gentoo and Portage.

Arch provides official COSMIC packages in `extra` and a clean binary install path. That makes nested-container builds smaller and faster. The current image ships 536 packages with no compiler toolchain. The Gentoo variant ships 905 with a full toolchain. WSL and ARM64 builds follow the same path.

This is a side project. Gentoo-based [RegicideOS](https://github.com/awdemos/RegicideOS) remains the primary distribution.

## One family, one build system

[RegicideOS](https://github.com/awdemos/RegicideOS) is the primary Gentoo base. RegicideOSArch is the faster Arch variant. Dagger is the shared, repeatable build discipline across both. It keeps build steps in code and artifacts checksummed. Releases go through the existing channels.

regicideDB is the Turso-backed per-agent database and audit substrate. Agent state and audit records live there, so a run can be reviewed after the fact.

Built in the open.

## Security is a practice

Security is a set of checks, not a badge.

The root filesystem is immutable Btrfs. Overlay snapshots cover `/etc`, `/var`, and `/usr`, and rollback is a command. Images are verified with SHA256 before install. Archive extraction is covered by hardened tests. Containers are rootless where possible, with Podman and Distrobox for app compatibility.

We do not claim final security review, end-to-end build certification, or bare-metal certification. See [STATUS.md](STATUS.md) for the source gates, runtime blockers, and what has actually been checked.

## Build

The Dagger pipeline produces a compressed rootfs tarball, a SquashFS live image, a bootable QCOW2 VM image, and with `--iso` a bootable live ISO at `build-system/arch/output/regicide-arch.iso`. A prebuilt live ISO is in the [v0.0.1 release](https://github.com/awdemos/RegicideOS/releases/tag/v0.0.1).

REQUIREMENTS

- 64-bit x86 processor
- 12GB disk space minimum (20GB recommended)
- UEFI firmware (or OVMF for VMs)
- Internet connection
- Docker or Podman for Dagger

ROOTLESS PODMAN

The Dagger engine image needs to create the `dagger0` bridge, so it cannot run under rootless Podman. If `docker` points at a rootless Podman socket, start the rootful socket:

> ```bash
> sudo systemctl enable --now podman.socket
> DOCKER_HOST=unix:///run/podman/podman.sock sudo -E dagger run python build-system/dagger_pipeline.py --plain
> ```

INSTALL DAGGER

```bash
curl -fsSL https://dl.dagger.io/dagger/install.sh | bash
```

BUILD THE QCOW2 IMAGE

```bash
cd /path/to/RegicideOSArch
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2
```

Outputs:
- `build-system/arch/output/regicide-arch.tar.xz`: compressed rootfs
- `build-system/arch/output/regicide-arch.img`: live SquashFS payload
- `build-system/arch/output/regicide-arch.qcow2`: bootable VM disk

SAFETY: `regicide-arch.img` is not a bootable USB image. It is the live SquashFS payload. Use the ISO for USB and bare metal.

PREBUILT LIVE ISO

Download the split ISO chunks from the [v0.0.1 release](https://github.com/awdemos/RegicideOS/releases/tag/v0.0.1), reassemble, and verify:

```bash
cat regicide-arch.iso.part* > regicide-arch.iso
sha256sum -c regicide-arch.iso.sha256
```

SAFETY: Always check the SHA256 digest before using a downloaded image.

The ISO boots under UEFI in QEMU or virt-manager, or from a USB drive. Identify the USB device (`/dev/sdX`), unmount its partitions, and write the ISO:

```bash
sudo umount /dev/sdX*
sudo dd if=regicide-arch.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

To rebuild a matching ISO from an existing tarball and SquashFS:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain \
  --iso \
  --from-tarball build-system/arch/output/regicide-arch.tar.xz \
  --from-squashfs build-system/arch/output/regicide-arch.img
```

BOOT THE IMAGE

```bash
sudo ./build-system/arch/output/run-qemu.sh
```

Or manually:

```bash
cp /usr/share/OVMF/OVMF_VARS.fd /tmp/ovmf-vars.fd
qemu-system-x86_64 \
    -enable-kvm -m 8G -smp 4 -cpu host -machine type=q35,accel=kvm \
    -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE.fd \
    -drive if=pflash,format=raw,file=/tmp/ovmf-vars.fd \
    -drive file=build-system/arch/output/regicide-arch.qcow2,format=qcow2,if=virtio \
    -netdev user,id=net0,hostfwd=tcp::2222-:22 \
    -device virtio-net-pci,netdev=net0 \
    -vga qxl -vnc localhost:1 \
    -serial file:/tmp/regicide-serial.log \
    -monitor unix:/tmp/regicide-monitor.sock,server,nowait \
    -daemonize
```

Connect via noVNC:

```bash
python -m websockify --web /usr/share/novnc 6081 localhost:5901
```

Then open `http://localhost:6081/vnc.html?host=localhost&port=6081&autoconnect=true`.

SAFETY: Default credentials are `regicide` / `regicide`. Root uses the same password. Change it on first boot.

BOOT THE LIVE ISO WITH VNC

The live ISO boots headlessly with a VNC viewer watching the COSMIC greeter:

```bash
cp /usr/share/OVMF/OVMF_VARS.fd /tmp/regicide-iso-vars.fd
chmod u+w /tmp/regicide-iso-vars.fd
qemu-img create -f qcow2 /tmp/regicide-iso-test.qcow2 30G
qemu-system-x86_64 -enable-kvm -m 8G -smp 4 -cpu host \
    -machine type=q35,accel=kvm \
    -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE.fd \
    -drive if=pflash,format=raw,file=/tmp/regicide-iso-vars.fd \
    -cdrom build-system/arch/output/regicide-arch.iso \
    -drive file=/tmp/regicide-iso-test.qcow2,format=qcow2,if=virtio \
    -netdev user,id=net0,hostfwd=tcp::2225-:22 \
    -device virtio-net-pci,netdev=net0 \
    -vga std -vnc :0
```

Connect any VNC client to `localhost:5900` and log in as `regicide` / `regicide` over forwarded SSH on port `2225`.

BUILD OPTIONS

| Flag | Purpose |
|------|---------|
| `--no-nvidia` | Skip the NVIDIA open-source driver stack (useful for CPU-only VMs or ISO prep). |
| `--no-defer-flatpaks` | Install all Flatpak apps during the image build instead of on first boot. |
| `--qcow2-size SIZE` | Set the output disk size, e.g. `30G` (default: `20G`). |
| `--qcow2-output PATH` | Set a custom output path for the QCOW2 image. |
| `--iso` | Also build a bootable live ISO (`build-system/arch/output/regicide-arch.iso`). |
| `--from-tarball PATH` | Reuse an existing tarball instead of rebuilding it in Dagger. |
| `--from-squashfs PATH` | Reuse an existing SquashFS image instead of rebuilding it in Dagger. |

Examples:

```bash
# Slim CPU-only VM image with no NVIDIA drivers and all Flatpaks pre-installed
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2 --no-nvidia --no-defer-flatpaks

# Encrypted build (uses GRUB + LUKS2; prompts for a passphrase)
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --encrypt
```

IMAGE BUILDER ENVIRONMENT VARIABLES

The QCOW2 builders read optional environment variables to size partitions. Defaults preserve the original layout.

| Variable | Default | Notes |
|----------|---------|-------|
| `REGICIDE_DISK_SIZE` | `20G` | Total raw disk size before QCOW2 conversion. |
| `REGICIDE_EFI_SIZE` | `512M` | EFI system partition. |
| `REGICIDE_ROOTS_SIZE` | `14G` (`12G` for encrypted builds) | Btrfs root partition. Increase if pre-installing many packages. |
| `REGICIDE_OVERLAY_SIZE` | `4G` | Overlay upperdir partition for writable `/etc`, `/var`, `/usr`. |

Example:

```bash
REGICIDE_ROOTS_SIZE=20G REGICIDE_OVERLAY_SIZE=8G \
  DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2
```

EXTREME BUILD PERFORMANCE

Use `--extreme` to prioritize build speed over artifact size:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_arm64.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_wsl.py --plain --extreme
```

Extreme mode uses level 1 compression. Parallel xz and SquashFS compression use all available CPU cores by default; WSL gzip remains single-threaded. The x86_64 pipeline also exports up to four artifact chunks concurrently. Artifacts are larger, and CPU, memory, disk, and network usage increase. Default build behavior is unchanged.

Set `REGICIDE_BUILD_JOBS` to cap compression workers or `REGICIDE_EXPORT_JOBS` to cap x86_64 export workers. Both values must be positive integers, and export concurrency must be between 1 and 4. For example:

```bash
REGICIDE_BUILD_JOBS=8 REGICIDE_EXPORT_JOBS=2 \
  DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme
```

After a successful build, metrics are written under `build-system/arch/output/` as `regicide-build-metrics.json` for x86_64, `regicide-build-metrics-arm64.json` for ARM64, and `regicide-build-metrics-wsl.json` for WSL. The JSON schema contains `profile` (`default` or `extreme`), integer `build_jobs` and `export_jobs` worker counts, `stages_seconds` mapping stage names to durations in seconds, numeric `total_seconds`, and `artifacts_bytes` mapping artifact names to sizes in bytes. Metrics contain no secrets or host paths.

WSL BUILD

A separate Dagger pipeline builds a WSL2-ready rootfs tarball.

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_wsl.py --plain
```

Output: `build-system/arch/output/regicide-arch-wsl.tar.gz`, a gzip-compressed rootfs for `wsl --import`.

From Windows PowerShell or CMD:

```powershell
wsl --import RegicideOSArch C:\WSL\RegicideOSArch \
  \\wsl$\<distro>\home\<user>\code\personal\RegicideOSArch\build-system\arch\output\regicide-arch-wsl.tar.gz \
  --version 2
```

Then start it:

```powershell
wsl -d RegicideOSArch
```

SAFETY: Default credentials are `regicide` / `regicide`. `wsl.conf` sets `regicide` as the default user and enables systemd.

## Operate

RegicideOSArch ships with a small update and rollback toolkit. It operates on the Btrfs `/overlay` subvolumes (`etc`, `var`, `usr`) and snapshots them under `/roots/.regicide-snapshots`. All commands require root privileges.

PACKAGE MANAGEMENT

Use `regicide-update` instead of `pacman`. Every transaction is snapshotted and can be rolled back:

```bash
# Sync package databases
sudo regicide-update sync

# Upgrade all installed packages
sudo regicide-update upgrade

# Install or remove packages
sudo regicide-update install rio firefox
sudo regicide-update remove firefox
```

If a transaction fails, `regicide-update` schedules a revert to the pre-transaction snapshot. Reboot to roll back.

SNAPSHOT ROLLBACK

```bash
# List available snapshot sets
sudo regicide-rollback list

# Revert to a snapshot at the next boot
sudo regicide-rollback revert 2026-07-08_12:00:00_pre_upgrade

# Cancel a pending revert
sudo regicide-rollback revert --cancel
```

The `regicide-rollback-apply.service` applies the chosen snapshot before `/etc`, `/var`, and `/usr` are mounted.

ROOTFS UPDATE

To replace the base rootfs with a newer release tarball:

```bash
# Download a release image
sudo regicide-image fetch https://example.com/regicide-arch.tar.xz \
  --checksum-url https://example.com/regicide-arch.tar.xz.sha256

# Install it into /roots using the SHA256 digest from the trusted release source
sudo regicide-image install /var/cache/regicide-image/regicide-arch.tar.xz \
  --checksum "$EXPECTED_SHA256"
```

SAFETY: Set `EXPECTED_SHA256` to the digest from the trusted release source. The development-only `--allow-unverified` option bypasses verification. Do not use it for release images.

This extracts the tarball into `/roots` and reseeds the overlay subvolumes. The next boot uses the new base system and preserves user data on the HOME partition.

## Agents

Deterministic steps an AI agent can follow. Paths assume the repo is cloned into the current working directory.

BUILD THE QCOW2 IMAGE

1. Run the Dagger pipeline.

   ```bash
   cd "$(pwd)"
   DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2
   ```

2. Verify the tarball exists.

   ```bash
   test -f "$(pwd)/build-system/arch/output/regicide-arch.tar.xz"
   ```

3. Verify the SquashFS image exists and is non-empty.

   ```bash
   test -s "$(pwd)/build-system/arch/output/regicide-arch.img"
   ```

4. Verify the QCOW2 image exists.

   ```bash
   test -s "$(pwd)/build-system/arch/output/regicide-arch.qcow2"
   ```

5. Success criterion: all commands return exit code `0` and the QCOW2 file has a partition table.

   ```bash
   sudo parted -s "$(pwd)/build-system/arch/output/regicide-arch.qcow2" print > /dev/null 2>&1
   ```

BOOT THE GENERATED QCOW2

1. Ensure no other QEMU process is holding the image.

   ```bash
   pkill -9 -f 'qemu-system-x86_64.*regicide-arch' 2>/dev/null || true
   ```

2. Start the VM with the generated runner script.

   ```bash
   sudo ./build-system/arch/output/run-qemu.sh
   ```

3. Success criterion: the VM reaches the COSMIC greeter. Log in as `regicide` / `regicide` and run:

   ```bash
   systemctl status systemd-logind
   ```

   It should report `active (running)`.

## Roadmap

- [x] Bootable Arch-based QCOW2 VM image
- [x] COSMIC Desktop integration
- [x] NVIDIA open-source driver installation
- [x] podman + distrobox container tooling
- [x] Rio terminal Flatpak with Wayland launch fix
- [x] SSH and sudo enabled for default user
- [ ] Bootable ISO / bare-metal installer
- [ ] Rust replacements of core utilities
- [ ] AI-native system agents
- [ ] Merge learnings back into main RegicideOS (Gentoo)

## Contributing

This is a side project. Primary development stays on [RegicideOS](https://github.com/awdemos/RegicideOS). Contributions here are welcome for Arch-specific improvements, faster CI builds, and COSMIC packaging experiments.

Found a bug? File an issue in this repository with the command you ran, full logs, and your environment.

## License

RegicideOSArch is licensed under the **GNU General Public License v3.0**.

Built on the foundation of Arch Linux and the COSMIC Desktop ecosystem.

<div align="center">

**© 2026 Andrew White · RegicideOSArch (side project of RegicideOS)**

</div>
````

- [ ] **Step 2: Run the check to confirm the green phase**

Run:

```bash
python3 /var/home/a/.tmp/opencode/regicideosarch_branding_check.py
```

Expected:

```text
PASS: headings, voice, links, 28 command fences, 2 tables preserved
```

This confirms the heading order, voice rules, retained links, all 28 command fences, and both kept tables.

### Task 4: Review status claims and commit the README

**Files:**
- Modify: `/var/home/a/code/RegicideOSArch/README.md`

- [ ] **Step 1: Check whitespace**

Run:

```bash
git -C /var/home/a/code/RegicideOSArch diff --check
```

Expected: no output and exit code `0`.

- [ ] **Step 2: Review the diff and the status gates manually**

Run:

```bash
git -C /var/home/a/code/RegicideOSArch diff -- README.md | sed -n '1,260p'
grep -nE "Outcome|certification|security review|Runtime and build gate" /var/home/a/code/RegicideOSArch/STATUS.md
grep -n "STATUS.md" /var/home/a/code/RegicideOSArch/README.md
```

Expected:

- The diff shows only `README.md` changes, with the new section order and the compact safety notes.
- `STATUS.md` line 9 states that final security review is pending, source certification is not claimed, end-to-end build certification is blocked, and there is no artifact, disposable-VM, or bare-metal certification. Line 19 starts the runtime/build gate section.
- `README.md` links `STATUS.md` at lines 9 and 43.

Manual decision checklist, using the diff output:

- Confirm the README does not claim final security review, end-to-end build certification, or bare-metal certification. The only occurrence of those phrases is the explicit negation in `Security is a practice`.
- Confirm the header development status stays within claims already present in the source README: Dagger outputs, COSMIC greeter login, `regicide` user login, preinstalled core apps, and ARM64 testing on NVIDIA Spark.
- Confirm `STATUS.md` remains linked as the gate for source results and runtime blockers.
- Confirm the safety notes remain: rootless Podman bridge limitation, `regicide-arch.img` not being a bootable USB image, default credentials, checksum requirement, and `--allow-unverified` warning.

If any item fails, edit `README.md` and rerun Task 3 Step 2 and Task 4 Step 1 before committing.

- [ ] **Step 3: Stage only README.md and verify the staged set**

Run:

```bash
git -C /var/home/a/code/RegicideOSArch add README.md
git -C /var/home/a/code/RegicideOSArch diff --cached --name-only
```

Expected:

```text
README.md
```

- [ ] **Step 4: Commit the rewrite**

Run:

```bash
git -C /var/home/a/code/RegicideOSArch commit -m "docs: rewrite RegicideOSArch README in site voice"
```

Expected: a local commit with one file changed, `README.md`. Do not push.

- [ ] **Step 5: Confirm the final state**

Run:

```bash
git -C /var/home/a/code/RegicideOSArch show --stat --oneline HEAD
git -C /var/home/a/code/RegicideOSArch status --short -- README.md
python3 /var/home/a/.tmp/opencode/regicideosarch_branding_check.py
```

Expected:

```text
PASS: headings, voice, links, 28 command fences, 2 tables preserved
```

The `git show` output names only `README.md`. The `git status` output for `README.md` is empty.

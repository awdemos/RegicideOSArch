"""Regression tests for the RegicideOSArch binary-install option, the
firefox-exclusion browser policy, and the ungoogled-chromium desktop-search
shortcut.

Each invariant fails silently in a shipped image if the build sources drift:

1. REGICIDE_BINARY_ONLY=1 must skip the AUR btrfs-assistant source build so
   the image is entirely pacman/Flatpak binaries (COSMIC itself is already
   pacman-binary on Arch, unlike the Gentoo variant's source overlay).
2. Firefox must not appear in any package list or post-install path.
3. A desktop entry named "Chromium" with Keywords=chromium must ship so the
   COSMIC app search resolves a plain "chromium" query to the
   ungoogled-chromium flatpak, which installs at build time (essential).

They parse the build sources; no Dagger engine, no QEMU, no root.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCH = ROOT / "build-system" / "arch"
POST_INSTALL = ARCH / "post-install.d"
PACKAGES = ROOT / "build-system" / "packages"
PIPELINE = ROOT / "build-system" / "dagger_pipeline.py"


def _code_lines(text: str) -> str:
    """Strip comment lines so policy comments mentioning firefox are kept
    while executable references are what get tested."""
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    ).lower()


# --- 1. binary-only option ----------------------------------------------------


def test_binary_only_skips_aur_source_build():
    src = (POST_INSTALL / "58-btrfs-assistant.sh").read_text()
    guard = src.index('REGICIDE_BINARY_ONLY')
    build = src.index('makepkg -sri')
    assert guard < build, (
        "the REGICIDE_BINARY_ONLY guard must precede the AUR makepkg build, "
        "or binary-only builds still compile from source"
    )
    assert "--usepkgonly" not in src  # Gentoo-only concept; sanity check


def test_pipeline_forwards_binary_only_env():
    src = PIPELINE.read_text()
    assert '"REGICIDE_BINARY_ONLY"' in src, (
        "the Dagger pipeline must forward REGICIDE_BINARY_ONLY into the "
        "post-install stages or the option is unreachable from the CLI"
    )
    assert 'os.environ.get("REGICIDE_BINARY_ONLY", "0")' in src, (
        "REGICIDE_BINARY_ONLY must default to 0: normal builds keep the "
        "AUR btrfs-assistant build"
    )


def test_every_post_install_d_pipeline_forwards_binary_only():
    # Class-level lock: every pipeline that runs the shared post-install.d
    # stages (which include 58-btrfs-assistant.sh) must forward the knob,
    # or REGICIDE_BINARY_ONLY=1 silently re-enables the AUR source build.
    # The WSL pipeline uses post-install-wsl.d (no source-build stage) and
    # the ext4 pipeline runs no post-install stages, so neither is covered.
    pipelines = sorted((ROOT / "build-system").glob("dagger_pipeline*.py"))
    covered = 0
    for pipeline in pipelines:
        src = pipeline.read_text()
        runs_shared_stages = "post_install_stage_names()" in src
        if runs_shared_stages:
            covered += 1
            assert '"REGICIDE_BINARY_ONLY"' in src, (
                f"{pipeline.name} runs the shared post-install.d stages but "
                "does not forward REGICIDE_BINARY_ONLY"
            )
    assert covered >= 2, (
        "expected amd64 + arm64 pipelines to run the shared stages; if the "
        "stage layout changed, revisit this test"
    )


def test_binary_only_does_not_break_verifiers():
    # No stage may hard-require btrfs-assistant, or binary-only builds fail.
    for name in ("90-verify.sh",):
        src = (POST_INSTALL / name).read_text().lower()
        assert "btrfs-assistant" not in src, (
            f"{name} requires btrfs-assistant; binary-only builds would fail"
        )
    stage8 = (ARCH / "stage8-vm-test.sh").read_text().lower()
    assert "btrfs-assistant" not in stage8


# --- 2. firefox exclusion -------------------------------------------------------


def test_no_firefox_in_package_lists_or_stages():
    for path in sorted(PACKAGES.glob("*.txt")):
        assert "firefox" not in path.read_text().lower(), (
            f"{path.name} lists firefox; ungoogled-chromium is the only "
            "bundled browser"
        )
    for path in sorted(POST_INSTALL.glob("*.sh")):
        code = _code_lines(path.read_text())
        assert "firefox" not in code and "mozilla" not in code, (
            f"{path.name} references firefox/mozilla in executable code"
        )


# --- 3. ungoogled-chromium desktop-search shortcut ------------------------------


def test_chromium_desktop_entry_matches_search():
    src = (POST_INSTALL / "70-flatpak-apps.sh").read_text()
    m = re.search(
        r"cat > /usr/share/applications/regicide-chromium\.desktop "
        r"<<'CHROMIUMEOF'\n(.*?)\nCHROMIUMEOF",
        src, re.S,
    )
    assert m, "no regicide-chromium.desktop entry is written into the image"
    entry = m.group(1)
    assert "Name=Chromium" in entry, (
        "the desktop entry must be named Chromium so app search matches"
    )
    assert re.search(r"^Keywords=.*chromium", entry, re.M), (
        "Keywords must contain chromium for desktop-search matching"
    )
    assert "io.github.ungoogled_software.ungoogled_chromium" in entry, (
        "the entry must launch the ungoogled-chromium flatpak"
    )
    assert "flatpak run" in entry


def test_ungoogled_chromium_is_essential_at_build_time():
    src = (POST_INSTALL / "70-flatpak-apps.sh").read_text()
    essential = src.split("ESSENTIAL_FLATPAKS=(", 1)[1].split(")", 1)[0]
    assert "io.github.ungoogled_software.ungoogled_chromium" in essential, (
        "ungoogled-chromium must install at build time so the shortcut and "
        "browser work on first boot without network"
    )
    deferred = src.split("DEFERRED_FLATPAKS=(", 1)[1].split(")", 1)[0]
    assert "ungoogled" not in deferred, (
        "ungoogled-chromium is essential; it must not sit in the deferred list"
    )
    # The desktop database must be refreshed after the entry is written.
    assert "update-desktop-database /usr/share/applications" in src
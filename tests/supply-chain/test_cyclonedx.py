"""Arch/pacman CycloneDX generator tests."""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CYCLONEDX = REPO / "supply-chain" / "cyclonedx.py"


def test_cyclonedx_from_pacman_db(tmp_path):
    pkgdb = tmp_path / "local"
    (pkgdb / "base-3-3").mkdir(parents=True)
    (pkgdb / "autoconf-2.73-1").mkdir(parents=True)
    out = tmp_path / "sbom.json"
    result = subprocess.run(
        [sys.executable, str(CYCLONEDX), "--pkgdb", str(pkgdb),
         "--name", "regicide-arch", "--version", "0.0.2",
         "--output", str(out), "--fixed-timestamp", "2026-12-05T00:00:00Z"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(out.read_text())
    assert doc["bomFormat"] == "CycloneDX"
    assert doc["specVersion"] == "1.5"
    names = {c["name"] for c in doc["components"]}
    assert names == {"base", "autoconf"}


def test_cyclonedx_missing_pkgdb(tmp_path):
    result = subprocess.run(
        [sys.executable, str(CYCLONEDX), "--pkgdb", str(tmp_path / "nope"),
         "--output", str(tmp_path / "o.json")],
        capture_output=True, text=True,
    )
    assert result.returncode == 2

#!/usr/bin/env python3
"""Generate a CycloneDX 1.5 JSON SBOM from an Arch/pacman database.

Usage:
    python3 supply-chain/cyclonedx.py --pkgdb <path-to-/var/lib/pacman/local> \
        --name RegicideOSArch --output cyclonedx.json

Reads each package dir name (name-version-arch) and writes a CycloneDX 1.5
document. Metadata-level: no file enumeration.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

CYCLONEDX_VERSION = "1.5"


def split_name_version_arch(dir_name: str):
    m = re.match(r"^(.*)-([^-]+)-([a-z0-9_][a-z0-9_.]*)$", dir_name)
    if m:
        return m.group(1), m.group(2), m.group(3)
    # Fallback: try last-hyphen split
    parts = dir_name.rsplit("-", 1)
    if len(parts) == 2:
        return parts[0], parts[1], ""
    return dir_name, "", ""


def iter_packages(pkgdb: Path):
    entries = []
    for pkg_dir in sorted(pkgdb.iterdir()):
        if not pkg_dir.is_dir():
            continue
        name, version, arch = split_name_version_arch(pkg_dir.name)
        entries.append({"name": name, "version": version, "arch": arch, "dir": pkg_dir.name})
    return entries


def resolve_version(repo_root: Path) -> str | None:
    try:
        import tomllib
        data = tomllib.load(open(repo_root / "pyproject.toml", "rb"))
        v = data.get("project", {}).get("version")
        return v or None
    except Exception:
        return None


def build_document(pkgdb: Path, name: str, version: str, timestamp=None) -> dict:
    stamp = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    packages = []
    for i, e in enumerate(iter_packages(pkgdb)):
        purl = f"pkg:apk/{e['name']}@{e['version']}?arch={e['arch']}" if e["arch"] else f"pkg:apk/{e['name']}@{e['version']}"
        packages.append({
            "type": "library",
            "bom-ref": f"pkg-{i:05d}",
            "name": e["name"],
            "version": e["version"],
            "purl": purl,
            "properties": [
                {"name": "regicide:pacman-dir", "value": e["dir"]},
            ],
        })
    return {
        "bomFormat": "CycloneDX",
        "specVersion": CYCLONEDX_VERSION,
        "serialNumber": "urn:uuid:00000000-0000-0000-0000-000000000000",
        "version": 1,
        "metadata": {
            "timestamp": stamp,
            "tools": [{"vendor": "RegicideOSArch", "name": "supply-chain/cyclonedx.py", "version": "0.1.0"}],
            "component": {
                "type": "operating-system",
                "bom-ref": "root",
                "name": name,
                "version": version,
            },
        },
        "components": packages,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate CycloneDX 1.5 JSON from an Arch pacman database")
    ap.add_argument("--pkgdb", required=True, type=Path)
    ap.add_argument("--name", default="RegicideOSArch")
    ap.add_argument("--version", default=None)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--fixed-timestamp", default=None)
    args = ap.parse_args(argv)

    if not args.pkgdb.is_dir():
        print(f"ERROR: pkgdb not found: {args.pkgdb}", file=sys.stderr)
        return 2
    if not args.version:
        args.version = resolve_version(Path(__file__).resolve().parent.parent)
        if not args.version:
            print("ERROR: no --version given and pyproject.toml version not found", file=sys.stderr)
            return 2

    doc = build_document(args.pkgdb, args.name, args.version, args.fixed_timestamp)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n")
    print(f"Wrote CycloneDX 1.5 SBOM ({len(doc['components'])} packages) to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

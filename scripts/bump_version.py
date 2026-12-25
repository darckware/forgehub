#!/usr/bin/env python3
"""Synchronize ForgeHub semantic version across VERSION, frontend/package.json,
and docs/releases/CHANGELOG.md.

Usage:
    python3 scripts/bump_version.py --check
    python3 scripts/bump_version.py patch --section Correções --note "Descrição"
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO_ROOT / "VERSION"
PACKAGE_JSON_FILE = REPO_ROOT / "frontend" / "package.json"
CHANGELOG_FILE = REPO_ROOT / "docs" / "releases" / "CHANGELOG.md"
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def read_current_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def compute_next_version(current: str, target: str) -> str:
    m = SEMVER_RE.match(current)
    if not m:
        raise ValueError(f"Current VERSION '{current}' is not valid X.Y.Z SemVer")
    major, minor, patch = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if target == "major":
        return f"{major + 1}.0.0"
    if target == "minor":
        return f"{major}.{minor + 1}.0"
    if target == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if not SEMVER_RE.match(target):
        raise ValueError(f"Invalid target version '{target}'. Use patch, minor, major, or X.Y.Z.")
    return target


def check_sync() -> int:
    v_file = read_current_version()
    pkg = json.loads(PACKAGE_JSON_FILE.read_text(encoding="utf-8"))
    v_pkg = str(pkg.get("version", "missing"))
    changelog_text = CHANGELOG_FILE.read_text(encoding="utf-8") if CHANGELOG_FILE.exists() else ""
    in_changelog = f"## [{v_file}]" in changelog_text
    ok = (v_file == v_pkg) and in_changelog
    print(f"VERSION={v_file} | frontend/package.json={v_pkg} | docs/releases/CHANGELOG.md={'ok' if in_changelog else 'MISSING'}")
    return 0 if ok else 1


def apply_bump(next_version: str, *, section: str, notes: list[str], release_date: str, dry_run: bool) -> None:
    pkg = json.loads(PACKAGE_JSON_FILE.read_text(encoding="utf-8"))
    pkg["version"] = next_version
    pkg_new = json.dumps(pkg, indent=2, ensure_ascii=False) + "\n"

    changelog_raw = CHANGELOG_FILE.read_text(encoding="utf-8") if CHANGELOG_FILE.exists() else "# Histórico de versões do ForgeHub\n\n"
    bullets = "\n".join(f"- {n.strip()}" for n in (notes or ["Atualização de versão."]))
    new_block = f"## [{next_version}] - {release_date}\n\n### {section}\n\n{bullets}\n\n"
    first_release = re.search(r"^## (?:\[|Não publicado)", changelog_raw, re.MULTILINE)
    if first_release:
        idx = first_release.start()
        changelog_new = changelog_raw[:idx] + new_block + changelog_raw[idx:]
    else:
        changelog_new = changelog_raw.rstrip() + "\n\n" + new_block

    if dry_run:
        print(f"[dry-run] Would bump ForgeHub to {next_version} ({release_date})")
        print(new_block.strip())
        return

    VERSION_FILE.write_text(f"{next_version}\n", encoding="utf-8")
    PACKAGE_JSON_FILE.write_text(pkg_new, encoding="utf-8")
    CHANGELOG_FILE.write_text(changelog_new, encoding="utf-8")
    print(f"Bumped ForgeHub to v{next_version} ({release_date})")


def main() -> int:
    parser = argparse.ArgumentParser(description="ForgeHub SemVer release helper")
    parser.add_argument("target", nargs="?", help="patch | minor | major | X.Y.Z")
    parser.add_argument("--check", action="store_true", help="Verify version files are in sync")
    parser.add_argument("--section", default="Modificações", choices=["Implementações", "Modificações", "Correções", "Segurança"])
    parser.add_argument("--note", action="append", default=[], help="Changelog bullet item (repeatable)")
    parser.add_argument("--date", default=date.today().isoformat(), help="Release date YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing")
    args = parser.parse_args()

    if args.check:
        return check_sync()
    if not args.target:
        parser.error("Specify target (patch|minor|major|X.Y.Z) or --check")
    apply_bump(compute_next_version(read_current_version(), args.target), section=args.section, notes=args.note, release_date=args.date, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

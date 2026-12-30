#!/usr/bin/env python3
"""Secret scanner for /root/memory/knowledge_base (CLI and Git pre-commit guard)."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path("/root/memory/knowledge_base")

FORBIDDEN_FILENAMES = {
    ".env",
    "auth.json",
    "gateway_state.json",
    "channel_directory.json",
}

FORBIDDEN_SUFFIXES = (
    ".env",
    ".key",
    ".pem",
    ".p12",
    ".db",
    ".db-shm",
    ".db-wal",
    ".sqlite",
    ".sqlite3",
)

ALLOWED_BINARY_SUFFIXES = (
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".svg",
)

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("OpenAI/Stripe/Anthropic key", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{20,})\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GitHub fine-grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("ForgeVault / ForgeRouter / ForgeAuth token", re.compile(r"\b(?:fv|fr|fa)_(?:live|test|sa|sk|pk)_[A-Za-z0-9_-]{12,}\b")),
    ("ForgeHub agt_ token", re.compile(r"\bagt_[A-Za-z0-9_-]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Telegram bot token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("JWT token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    # Exclude ${ENV_VAR} placeholders in example compose files
    ("Database URL with embedded password", re.compile(r"\b(?:postgres(?:ql)?|mysql|redis|amqp)://[^:\s/]+:(?!\$\{)[^@\s]{4,}@", re.I)),
    ("Hardcoded password/token assignment", re.compile(r"(?i)\b(?:api_key|secret_key|password|access_token|bot_token)\s*[:=]\s*[\"']?(?!\$\{)[A-Za-z0-9/+_.-]{16,}[\"']?")),
]


def check_filename(path: Path) -> list[str]:
    issues: list[str] = []
    name = path.name.lower()
    if name in FORBIDDEN_FILENAMES or name.startswith(".env.") or name.endswith("-vault.json"):
        issues.append(f"{path}: forbidden sensitive filename")
    if name.endswith(FORBIDDEN_SUFFIXES):
        issues.append(f"{path}: forbidden file extension")
    return issues


def scan_text(text: str, label: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for desc, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(f"{label}:{lineno}: matched {desc}")
    return findings


def scan_files(paths: list[Path]) -> list[str]:
    findings: list[str] = []
    for p in paths:
        if p.is_symlink():
            findings.append(f"{p}: symlink not allowed in knowledge_base")
            continue
        if not p.is_file():
            continue
        if ".git" in p.parts:
            continue
        findings.extend(check_filename(p))
        if p.suffix.lower() in ALLOWED_BINARY_SUFFIXES:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings.append(f"{p}: unapproved binary file in knowledge_base")
            continue
        findings.extend(scan_text(text, str(p)))
    return findings


def staged_files() -> list[Path]:
    out = subprocess.check_output(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        cwd=REPO_ROOT,
        text=True,
    )
    return [REPO_ROOT / line.strip() for line in out.splitlines() if line.strip()]


def all_repo_files() -> list[Path]:
    return [
        p
        for p in sorted(REPO_ROOT.rglob("*"))
        if (p.is_file() or p.is_symlink()) and ".git" not in p.parts and "__pycache__" not in p.parts
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan /root/memory/knowledge_base for secrets.")
    parser.add_argument("--staged", action="store_true", help="Scan only git staged files.")
    args = parser.parse_args()

    files = staged_files() if args.staged else all_repo_files()
    findings = scan_files(files)
    if findings:
        print("SECRET SCAN FAILED — commit/sync blocked:", file=sys.stderr)
        for item in findings:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print(f"Knowledge Base secret scan OK: {len(files)} file(s) scanned, 0 findings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

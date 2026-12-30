"""ECO-075: Foundation and Knowledge Base private Git repos, hooks, scanners, and Athos sync crons."""
import importlib.util
import stat
import sys
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("mem_verifier", Path(__file__).parents[1] / "checklist_verifier.py")
v = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = v
SPEC.loader.exec_module(v)


def _make_repo(tmp_path: Path, name: str, script_name: str, remote: str) -> dict:
    repo = tmp_path / name
    (repo / ".git" / "hooks").mkdir(parents=True)
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    (repo / "README.md").write_text("# OK\n", encoding="utf-8")

    script = tmp_path / script_name
    script.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return {
        "label": name,
        "repo_root": repo,
        "expected_remote": remote,
        "origin_url": f"https://github.com/{remote}.git",
        "athos_script": script,
        "script_name": script_name,
        "secret_scan_ok": True,
        "secret_scan_error": None,
    }


def test_healthy_foundation_and_kb_pass(tmp_path):
    specs = [
        _make_repo(tmp_path, "hermes-foundation", "sync_foundation.sh", "darckware/hermes-foundation"),
        _make_repo(tmp_path, "hermes-knowledge-base", "sync_knowledge_base.sh", "darckware/hermes-knowledge-base"),
    ]
    cron_jobs = [
        {"name": "sync-foundation", "script": "sync_foundation.sh", "enabled": True, "last_status": "ok"},
        {"name": "sync-knowledge-base", "script": "sync_knowledge_base.sh", "enabled": True, "last_status": "ok"},
    ]
    assert v.memory_repos_findings(specs, cron_jobs) == []


def test_missing_remote_hook_symlink_and_forbidden_files_flagged(tmp_path):
    fnd = _make_repo(tmp_path, "hermes-foundation", "sync_foundation.sh", "darckware/hermes-foundation")
    kb = _make_repo(tmp_path, "hermes-knowledge-base", "sync_knowledge_base.sh", "darckware/hermes-knowledge-base")
    fnd["origin_url"] = ""
    (Path(fnd["repo_root"]) / ".git" / "hooks" / "pre-commit").unlink()
    (Path(kb["repo_root"]) / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (Path(kb["repo_root"]) / "link.md").symlink_to(Path(kb["repo_root"]) / "README.md")

    cron_jobs = [
        {"name": "sync-foundation", "script": "sync_foundation.sh", "enabled": False, "last_status": "failed"},
        {"name": "sync-knowledge-base", "script": "sync_knowledge_base.sh", "enabled": True, "state": "paused"},
    ]
    fnd["secret_scan_ok"] = False
    fnd["secret_scan_error"] = "1 finding"

    findings = v.memory_repos_findings([fnd, kb], cron_jobs)
    assert any("origin remote" in f for f in findings)
    assert any("pre-commit" in f for f in findings)
    assert any("secret_scan failed" in f for f in findings)
    assert any(".env" in f for f in findings)
    assert any("symlink" in f for f in findings)
    assert any("disabled" in f for f in findings)
    assert any("latest run failed" in f for f in findings)
    assert any("paused" in f for f in findings)

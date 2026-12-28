"""ECO-074: hermes-agents Git repository hygiene, Athos sync cron, and Google Drive offsite backup."""
import importlib.util
import stat
import sys
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("ha_verifier", Path(__file__).parents[1] / "checklist_verifier.py")
v = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = v
SPEC.loader.exec_module(v)


def _make_healthy_repo(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "hermes-agents"
    (repo / ".git" / "hooks").mkdir(parents=True)
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    (repo / "lara").mkdir()
    (repo / "lara" / "SOUL.md").write_text("# Lara\n", encoding="utf-8")

    script = tmp_path / "sync_hermes_agents.sh"
    script.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return repo, script


def test_healthy_hermes_agents_passes(tmp_path):
    repo, script = _make_healthy_repo(tmp_path)
    cron_jobs = [{"name": "sync-hermes-agents", "script": "sync_hermes_agents.sh", "enabled": True, "last_status": "ok"}]
    target = {"enabled": True, "paths": [str(repo)]}
    assert v.hermes_agents_repo_findings(repo, script, cron_jobs, target, latest_backup_status="ok") == []


def test_symlink_and_forbidden_files_are_flagged(tmp_path):
    repo, script = _make_healthy_repo(tmp_path)
    (repo / "lara" / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (repo / "lara" / "auth.json").write_text("{}\n", encoding="utf-8")
    (repo / "lara" / "link.md").symlink_to(repo / "lara" / "SOUL.md")

    cron_jobs = [{"name": "sync-hermes-agents", "script": "sync_hermes_agents.sh", "enabled": True, "last_status": "ok"}]
    target = {"enabled": True, "paths": [str(repo)]}
    findings = v.hermes_agents_repo_findings(repo, script, cron_jobs, target)
    assert any(".env" in f for f in findings)
    assert any("auth.json" in f for f in findings)
    assert any("symlink" in f for f in findings)


def test_missing_hook_secret_failure_disabled_cron_and_backup_are_flagged(tmp_path):
    repo, script = _make_healthy_repo(tmp_path)
    (repo / ".git" / "hooks" / "pre-commit").unlink()
    cron_jobs = [{"name": "sync-hermes-agents", "script": "sync_hermes_agents.sh", "enabled": False, "last_status": "error"}]
    target = {"enabled": False, "paths": ["/other/path"]}

    findings = v.hermes_agents_repo_findings(
        repo,
        script,
        cron_jobs,
        target,
        latest_backup_status="failed",
        secret_scan_ok=False,
        secret_scan_error="1 finding",
    )
    assert any("pre-commit" in f for f in findings)
    assert any("secret_scan failed" in f for f in findings)
    assert any("disabled" in f and "cron" in f for f in findings)
    assert any("latest run failed" in f for f in findings)
    assert any("offsite backup target 'hermes-agents' is disabled" in f for f in findings)
    assert any("does not include" in f for f in findings)
    assert any("latest Google Drive backup run failed" in f for f in findings)


def test_paused_cron_interrupted_backup_and_key_files_are_flagged(tmp_path):
    repo, script = _make_healthy_repo(tmp_path)
    (repo / "lara" / "private.pem").write_text("dummy\n", encoding="utf-8")
    cron_jobs = [
        {"name": "sync-hermes-agents", "script": "sync_hermes_agents.sh", "enabled": True, "state": "paused", "last_status": "ok"}
    ]
    target = {"enabled": True, "paths": [str(repo)]}
    findings = v.hermes_agents_repo_findings(repo, script, cron_jobs, target, latest_backup_status="interrupted")
    assert any("private.pem" in f for f in findings)
    assert any("is paused" in f for f in findings)
    assert any("interrupted" in f for f in findings)


def test_eco070_soul_sync_and_crlf_canonical_hash(tmp_path):
    import hashlib

    kh_spec = importlib.util.spec_from_file_location("kh_mod", Path(__file__).parents[1] / "knowledge_hygiene.py")
    kh = importlib.util.module_from_spec(kh_spec)
    sys.modules[kh_spec.name] = kh
    kh_spec.loader.exec_module(kh)

    (tmp_path / "lara").mkdir()
    (tmp_path / "maia").mkdir()
    for ch in ("whatsapp", "site", "email"):
        (tmp_path / "lara" / f"ATENDIMENTO_{ch.upper()}.md").write_text("ok\n", encoding="utf-8")
    (tmp_path / "maia" / "ATENDIMENTO_WHATSAPP.md").write_text("ok\n", encoding="utf-8")
    # CRLF + no trailing newline in SOUL.md should still match canonical ForgeHub hash
    (tmp_path / "lara" / "SOUL.md").write_bytes(b"# Lara SOUL\r\nLinha 2")

    ok_hash = hashlib.sha256(b"ok\n").hexdigest()
    soul_hash = hashlib.sha256(b"# Lara SOUL\nLinha 2\n").hexdigest()
    hashes = {
        ("lara", "whatsapp"): ok_hash,
        ("lara", "site"): ok_hash,
        ("lara", "email"): ok_hash,
        ("maia", "whatsapp"): ok_hash,
        ("lara", "soul"): soul_hash,
    }
    assert kh.service_rule_findings(hashes, profiles=tmp_path, legacy=()) == []

    # Mutate SOUL.md on disk -> drift detected
    (tmp_path / "lara" / "SOUL.md").write_text("# Lara SOUL alterado\n", encoding="utf-8")
    drift = kh.service_rule_findings(hashes, profiles=tmp_path, legacy=())
    assert any("lara/soul" in f and "differs from ForgeHub" in f for f in drift)

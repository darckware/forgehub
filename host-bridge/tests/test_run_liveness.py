"""MSG-076: only a restarted bridge that finds nothing left of a run may say it ended."""
import asyncio
import importlib
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_liveness as rl

LATER = "2999-01-01T00:00:00"


def _start(run_id, code, **extra):
    proc = subprocess.Popen([sys.executable, "-c", code], start_new_session=True,
                            env={**os.environ, rl.RUN_MARKER_ENV: run_id, **extra}, stdout=subprocess.PIPE, text=True)
    run = {"run_id": run_id, "status": "stale", "marked": True, "pid": proc.pid,
           "started_at": "2026-12-30T10:00:00", "proc_identity": rl.identity(proc.pid)}
    return proc, run


def _wait_gone(pid):
    for _ in range(100):
        if not Path(f"/proc/{pid}").exists():
            return
        time.sleep(0.02)


def test_a_run_with_nothing_left_is_proven_ended():
    proc, run = _start(str(uuid.uuid4()), "pass")
    proc.wait()
    proof = rl.ended_proof(run, bridge_started_at=LATER)
    assert proof["run_id"] == run["run_id"] and proof["pid"] == proc.pid


def test_a_live_process_is_never_proven_ended():
    proc, run = _start(str(uuid.uuid4()), "import time;time.sleep(30)")
    try:
        assert rl.same_process_alive(proc.pid, run["proc_identity"]) is True
        assert rl.ended_proof(run, bridge_started_at=LATER) is None
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.parametrize("detached,clean_env", [(False, False), (True, False), (False, True)])
def test_a_child_left_behind_blocks_the_proof(detached, clean_env):
    """In the run's session without the marker, or in its own session with it."""
    code = ("import subprocess,sys;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'],"
            f"start_new_session={detached},env={{}} if {clean_env} else None,"
            "stdout=subprocess.DEVNULL);print(p.pid,flush=True)")
    proc, run = _start(str(uuid.uuid4()), code)
    child = int(proc.stdout.readline())
    proc.wait()
    try:
        assert rl.ended_proof(run, bridge_started_at=LATER) is None
    finally:
        os.kill(child, 9)
        _wait_gone(child)
    assert rl.ended_proof(run, bridge_started_at=LATER) is not None


def test_a_reused_pid_is_not_the_run():
    proc, run = _start(str(uuid.uuid4()), "import time;time.sleep(30)")
    try:
        other = {**run, "run_id": str(uuid.uuid4()),
                 "proc_identity": {**run["proc_identity"], "start_ticks": run["proc_identity"]["start_ticks"] - 1}}
        assert rl.same_process_alive(proc.pid, other["proc_identity"]) is False
        assert rl.ended_proof(other, bridge_started_at=LATER) is not None
    finally:
        proc.kill()
        proc.wait()


def test_a_reboot_ends_every_process():
    identity = {**rl.identity(os.getpid()), "boot_id": "another-boot"}
    assert rl.same_process_alive(os.getpid(), identity) is False


@pytest.mark.parametrize("change", [
    {"marked": None}, {"process": object()}, {"status": "running"}, {"started_at": LATER}, {"proc_identity": {}}, {"exit_code": 0}])
def test_what_cannot_be_proven_stays_unknown(change):
    proc, run = _start(str(uuid.uuid4()), "pass")
    proc.wait()
    assert rl.ended_proof({**run, **change}, bridge_started_at="2998-01-01T00:00:00") is None


def test_an_unreadable_process_proves_nothing(monkeypatch):
    proc, run = _start(str(uuid.uuid4()), "pass")
    proc.wait()

    def refuse(_):
        raise rl.Unreadable("denied")

    monkeypatch.setattr(rl, "_stat", refuse)
    assert rl.ended_proof(run, bridge_started_at=LATER) is None


@pytest.fixture
def bridge(monkeypatch, tmp_path):
    monkeypatch.setenv("FORGEHUB_BRIDGE_TOKEN", "test-token")
    monkeypatch.setenv("FORGEHUB_RUN_STATE_DIR", str(tmp_path / "import"))
    module = importlib.import_module("app")
    monkeypatch.setattr(module, "BRIDGE_TOKEN", "test-token")
    monkeypatch.setattr(module, "AGENT_RUN_STATE_DIR", tmp_path)
    monkeypatch.setattr(module, "_agent_runs", {})
    return module


def _request(bridge, tmp_path):
    return bridge.AgentRunRequest(run_id=str(uuid.uuid4()), runtime_type="claude", project_path=str(tmp_path),
                                  prompt="x", mode="execute", max_seconds=60)


def test_the_whole_way_through_a_restart(bridge, monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, "_agent_run_command",
                        lambda *_: ([sys.executable, "-c", "import time;time.sleep(60)"], dict(os.environ)))
    monkeypatch.setattr(bridge, "_monitor_agent_run", lambda *a: None)
    req = _request(bridge, tmp_path)
    asyncio.run(bridge.start_agent_run(req, "test-token"))
    proc = bridge._agent_runs[req.run_id]["process"]
    try:
        # The bridge restarts and the run is still there: running, no proof.
        monkeypatch.setattr(bridge, "_agent_runs", {})
        monkeypatch.setattr(bridge, "_BRIDGE_STARTED_AT", LATER)
        bridge._load_agent_runs()
        seen = asyncio.run(bridge.get_agent_run(req.run_id, "test-token"))
        assert seen["status"] == "running" and "ended_proof" not in seen
    finally:
        proc.kill()
        proc.wait()
    seen = asyncio.run(bridge.get_agent_run(req.run_id, "test-token"))
    assert seen["status"] == "stale" and seen["ended_proof"]["run_id"] == req.run_id


def test_a_monitored_run_is_not_called_stale_before_its_monitor_speaks(bridge, monkeypatch):
    bridge._agent_runs["r"] = {"run_id": "r", "status": "running", "pid": 2 ** 22 + 1, "process": object(),
                               "started_at": "2026-12-30T10:00:00", "marked": True}
    monkeypatch.setattr(bridge, "_persist_agent_run", lambda *_: None)
    assert asyncio.run(bridge.get_agent_run("r", "test-token"))["status"] == "running"


def test_a_run_that_never_started_is_a_known_failure(bridge, monkeypatch, tmp_path):
    from fastapi import HTTPException
    monkeypatch.setattr(bridge, "_agent_run_command", lambda *_: (["/nonexistent/cli"], {}))
    req = _request(bridge, tmp_path)
    with pytest.raises(HTTPException):
        asyncio.run(bridge.start_agent_run(req, "test-token"))
    seen = asyncio.run(bridge.get_agent_run(req.run_id, "test-token"))
    assert seen["status"] == "failed" and "failed to start" in seen["error"]

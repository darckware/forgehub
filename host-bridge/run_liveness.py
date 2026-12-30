"""Proof that a governed run ended after the bridge lost sight of it (MSG-076, 30/12/2026).

A dead pid alone proves little: the runtime may have left children behind, and the pid may have
been given to another process. So each run is started with its own marker in the environment
(inherited by everything it starts) and its process identity is recorded. A run is proven ended
only when a *new* bridge process finds no process of its session and none carrying its marker.
Anything that cannot be read means "not proven", never "ended".

Limit: work handed to something outside the run (a container, systemd-run, a command on another
machine, a child that dropped both the session and the environment) is not the run's process and is
not seen. Whoever decides on the case checks its effects.
"""
import time
from datetime import datetime
from pathlib import Path

RUN_MARKER_ENV = "FORGEHUB_RUN_MARKER"
PROC = Path("/proc")
METHOD = "session+marker scan"


class Unreadable(Exception):
    """A process could not be inspected: nothing can be proven."""


def boot_id() -> str:
    return (PROC / "sys/kernel/random/boot_id").read_text().strip()


def _stat(pid: int) -> tuple[str, int, int] | None:
    """(state, session id, start ticks), or None when the process is gone."""
    try:
        raw = (PROC / str(pid) / "stat").read_text(errors="replace")
    except (FileNotFoundError, ProcessLookupError):
        return None
    except OSError as exc:
        raise Unreadable(str(exc)) from exc
    # The command name is in parentheses and may itself hold spaces or parentheses.
    fields = raw.rsplit(")", 1)[1].split()
    return fields[0], int(fields[3]), int(fields[19])


def identity(pid: int) -> dict:
    """What tells this process from a later one with the same pid."""
    try:
        stat = _stat(pid)
        return {"boot_id": boot_id(), "start_ticks": stat[2]} if stat else {}
    except (Unreadable, OSError, ValueError, IndexError):
        return {}


def same_process_alive(pid: int | None, recorded: dict | None) -> bool | None:
    """Whether the recorded process itself is alive; None when its identity wasn't recorded."""
    if not pid or not (recorded or {}).get("start_ticks"):
        return None
    try:
        if recorded["boot_id"] != boot_id():
            return False
        stat = _stat(pid)
    except (Unreadable, OSError, ValueError, IndexError):
        return True  # can't tell: keep it
    return stat is not None and stat[2] == recorded["start_ticks"] and stat[0] not in ("Z", "X")


def _survivors(run_id: str, pid: int | None, recorded: dict) -> list[int]:
    marker = f"{RUN_MARKER_ENV}={run_id}".encode()
    same_boot = recorded.get("boot_id") == boot_id()
    leader = _stat(pid) if pid and same_boot else None
    # The kernel never reuses a pid while its session still has members, so a leader with another
    # start time means the run's session is gone and this one belongs to somebody else.
    reused = leader is not None and leader[2] != recorded.get("start_ticks")
    found = []
    for entry in PROC.iterdir():
        if not entry.name.isdigit():
            continue
        other = int(entry.name)
        stat = _stat(other)
        if stat is None or stat[0] in ("Z", "X"):
            continue
        if pid and same_boot and not reused and stat[1] == pid:
            found.append(other)
            continue
        try:
            environ = (entry / "environ").read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError as exc:
            raise Unreadable(str(exc)) from exc
        if marker in environ.split(b"\0"):
            found.append(other)
    return found


def ended_proof(run: dict, *, bridge_started_at: str) -> dict | None:
    """The evidence that this run ended, or None. Only for a run another bridge process started."""
    run_id, started_at = run.get("run_id"), run.get("started_at")
    if (not run_id or not started_at or not run.get("marked") or "process" in run
            or run.get("exit_code") is not None  # its monitor saw the end: another kind of doubt
            or run.get("status") != "stale" or started_at >= bridge_started_at):
        return None
    recorded = run.get("proc_identity") or {}
    if run.get("pid") and not recorded.get("start_ticks"):
        return None
    try:
        # Twice: a process that forks and exits while /proc is being read could slip through once.
        for attempt in range(2):
            if attempt:
                time.sleep(0.05)
            if _survivors(run_id, run.get("pid"), recorded):
                return None
    except (Unreadable, OSError, ValueError, IndexError):
        return None
    return {"run_id": run_id, "method": METHOD, "pid": run.get("pid"), "run_started_at": started_at,
            "bridge_started_at": bridge_started_at, "observed_at": datetime.now().isoformat()}

"""Script library helpers (Remote Access plan step 1, 2026-10-16).

* `render_script`: the library script ready to run -- each declared parameter
  becomes a variable set before the content, its value quoted for the shell
  (PowerShell single quotes, POSIX `shlex.quote`). Values are never spliced
  into the script text, so a value can't become code.
* `compatible`: whether a script's platform fits a machine's OS.
* `next_run`: when a schedule fires next (once / weekly in its timezone).
"""
from __future__ import annotations

import re
import shlex
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

PARAM_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,40}$")
VAULT_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,119}$")
VAULT_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
# A patterned value longer than this is refused before the regex runs, so an
# admin's own pattern can't be made to backtrack over a huge input.
MAX_PATTERNED_VALUE_LENGTH = 1024


class ScriptError(ValueError):
    pass


def shell_for(platform: str) -> str:
    return "powershell" if platform == "windows" else "sh"


def compatible(platform: str, os_family: str | None) -> bool:
    """A Windows script runs on Windows; a Linux script on Linux (or a
    machine whose OS was never stated -- every pre-2026-10-15 server); a
    macOS script on macOS."""
    if platform == "linux":
        return os_family in ("linux", None)
    return os_family == platform


def validate_parameters(parameters: list) -> list[dict]:
    out, seen = [], set()
    for p in parameters or []:
        if not isinstance(p, dict):
            raise ScriptError("Each parameter must be an object")
        name = str(p.get("name", "")).strip()
        if not PARAM_NAME_RE.match(name):
            raise ScriptError(f"Invalid parameter name '{name}' (use UPPER_CASE letters, digits, _)")
        if name in seen:
            raise ScriptError(f"Parameter '{name}' declared twice")
        seen.add(name)
        default = p.get("default")
        default = None if default in (None, "") else str(default)
        param = {
            "name": name,
            "label": str(p.get("label") or name)[:120],
            "required": bool(p.get("required", False)),
            "default": default,
            "secret": bool(p.get("secret", False)),
        }
        # Left blank, the value is read from ForgeVault by this name at run time
        # (fixed infrastructure such as the RustDesk server, never kept in the
        # script). With `vault_field` the secret holds a JSON object and the
        # parameter takes that one field, so related values stay together.
        if vault := p.get("vault_secret"):
            vault = str(vault).strip()
            if not VAULT_NAME_RE.match(vault):
                raise ScriptError(f"Parameter '{name}': vault_secret must be an UPPER_SNAKE secret name")
            param["vault_secret"] = vault
            if field := p.get("vault_field"):
                field = str(field).strip()
                if not VAULT_FIELD_RE.match(field):
                    raise ScriptError(f"Parameter '{name}': vault_field must be a lower_snake field name")
                param["vault_field"] = field
        # A choice parameter: the value must be one of `options` (shown as a
        # select). Only stored when set, so plain parameters keep their shape.
        if options := p.get("options"):
            options = [str(o) for o in options]
            if len(options) > 20 or any(not o or len(o) > 60 for o in options) or len(set(options)) != len(options):
                raise ScriptError(f"Parameter '{name}': options must be 1-20 distinct, non-empty values")
            if default is not None and default not in options:
                raise ScriptError(f"Parameter '{name}': the default must be one of its options")
            param["options"] = options
        # A validated parameter: a non-empty value must match `pattern` whole
        # (e.g. a number range, a path under /var/log). Checked before anything
        # runs, so a bad value never reaches a machine. Only stored when set.
        if pattern := p.get("pattern"):
            pattern = str(pattern)
            if len(pattern) > 300:
                raise ScriptError(f"Parameter '{name}': pattern is too long")
            try:
                compiled = re.compile(pattern)
            except re.error as exc:
                raise ScriptError(f"Parameter '{name}': invalid pattern ({exc})") from exc
            if default is not None and (len(default) > MAX_PATTERNED_VALUE_LENGTH or not compiled.fullmatch(default)):
                raise ScriptError(f"Parameter '{name}': the default must match its pattern")
            param["pattern"] = pattern
        out.append(param)
    return out


def resolve_values(parameters: list[dict], values: dict | None) -> tuple[dict[str, str], list[str]]:
    """(name -> value, secret values to mask). Unknown names are refused."""
    values = {k: ("" if v is None else str(v)) for k, v in (values or {}).items()}
    declared = {p["name"]: p for p in parameters}
    if unknown := set(values) - set(declared):
        raise ScriptError(f"Unknown parameter(s): {', '.join(sorted(unknown))}")
    resolved, secrets = {}, []
    for p in parameters:
        value = values.get(p["name"])
        if value in (None, ""):
            value = p["default"]
        if value in (None, ""):
            if p["required"]:
                raise ScriptError(f"Parameter '{p['label']}' is required")
            value = ""
        if "\x00" in value:
            raise ScriptError(f"Parameter '{p['label']}' has an invalid character")
        if value and p.get("options") and value not in p["options"]:
            raise ScriptError(f"Parameter '{p['label']}' must be one of: {', '.join(p['options'])}")
        if value and p.get("pattern") and (len(value) > MAX_PATTERNED_VALUE_LENGTH
                                           or not re.fullmatch(p["pattern"], value)):
            raise ScriptError(f"Parameter '{p['label']}' has an invalid value")
        resolved[p["name"]] = value
        if p["secret"] and value:
            secrets.append(value)
    return resolved, secrets


# PowerShell treats ASCII ' and Unicode curly/single quotes identically as
# single-quoted string delimiters, so all five must be doubled to prevent breakout.
_PS_SINGLE_QUOTES = ("'", "\u2018", "\u2019", "\u201a", "\u201b")


def _ps_quote(value: str) -> str:
    escaped = value
    for q in _PS_SINGLE_QUOTES:
        if q in escaped:
            escaped = escaped.replace(q, q + q)
    return "'" + escaped + "'"


def render_script(platform: str, content: str, values: dict[str, str]) -> str:
    if not values:
        return content
    if platform == "windows":
        prelude = "".join(f"${name} = {_ps_quote(value)}\n" for name, value in values.items())
        return prelude + content
    prelude = "".join(f"{name}={shlex.quote(value)}\n" for name, value in values.items())
    if content.startswith("#!"):
        first_nl = content.find("\n")
        if first_nl != -1:
            return content[: first_nl + 1] + prelude + content[first_nl + 1 :]
    return prelude + content


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ScriptError(f"Unknown timezone '{name}'") from exc


def validate_schedule(kind: str, run_at: datetime | None, weekdays: list | None,
                      time_of_day: str | None, tz: str) -> None:
    _zone(tz)
    if kind == "once":
        if run_at is None:
            raise ScriptError("A one-time schedule needs a date and time")
    elif kind == "weekly":
        if not weekdays or any(d not in range(1, 8) for d in weekdays):
            raise ScriptError("Pick at least one weekday")
        if not time_of_day or not TIME_RE.match(time_of_day):
            raise ScriptError("Time must be HH:MM")
    else:
        raise ScriptError("Unknown schedule kind")


def next_run(kind: str, run_at: datetime | None, weekdays: list | None, time_of_day: str | None,
             tz: str, after: datetime) -> datetime | None:
    """Next fire time strictly after `after` (UTC-aware), or None when a
    one-time schedule is in the past."""
    if kind == "once":
        if run_at is None:
            return None
        run_at = run_at if run_at.tzinfo else run_at.replace(tzinfo=_zone(tz))
        return run_at.astimezone(timezone.utc) if run_at > after else None
    zone = _zone(tz)
    hour, minute = (int(x) for x in (time_of_day or "00:00").split(":"))
    local_after = after.astimezone(zone)
    for offset in range(0, 8):
        day = (local_after + timedelta(days=offset)).date()
        if day.isoweekday() not in (weekdays or []):
            continue
        candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
        if candidate > local_after:
            return candidate.astimezone(timezone.utc)
    return None

#!/usr/bin/env bash
# Nightly allowlist-only sync of canonical Hermes agent profiles to /root/project/hermes-agents
# and private GitHub repository darckware/hermes-agents (approved by Marcelo on 2026-12-27).
#
# Governance:
# - Owned by Athos, scheduled via Hermes cron (01:30 BRT, before 02:00 BRT Google Drive offsite backup),
#   visible on ForgeHub -> Crons and audited daily by ECO-074.
# - Never symlinks /root/.hermes/profiles/; copies ONLY allowlisted Markdown files via sync_agents.py.
# - Runs secret_scan.py and relies on the mandatory .git/hooks/pre-commit hook (never --no-verify).
set -euo pipefail

REPO_DIR="/root/project/hermes-agents"
LOCK_FILE="/run/sync_hermes_agents.lock"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "sync_hermes_agents: another run is already active; skipping."
  exit 0
fi

if [[ -L "$REPO_DIR" ]] || [[ ! -d "$REPO_DIR/.git" ]]; then
  echo "ERROR: $REPO_DIR must be a non-symlink git repository." >&2
  exit 1
fi

HOOK="$REPO_DIR/.git/hooks/pre-commit"
SYNC_SCRIPT="$REPO_DIR/scripts/sync_agents.py"
SCAN_SCRIPT="$REPO_DIR/scripts/secret_scan.py"

for guarded in "$HOOK" "$SYNC_SCRIPT" "$SCAN_SCRIPT"; do
  if [[ -L "$guarded" ]] || [[ ! -f "$guarded" ]]; then
    echo "ERROR: required non-symlink file missing: $guarded" >&2
    exit 1
  fi
done
if [[ ! -x "$HOOK" ]]; then
  echo "ERROR: mandatory pre-commit hook is not executable: $HOOK" >&2
  exit 1
fi

# Block any symlinks inside the repository working tree before running scripts or staging.
SYMLINKS="$(find "$REPO_DIR" -path "$REPO_DIR/.git" -prune -o -type l -print)"
if [[ -n "$SYMLINKS" ]]; then
  echo "ERROR: forbidden symlink(s) detected inside $REPO_DIR:" >&2
  echo "$SYMLINKS" >&2
  exit 1
fi

python3 "$SYNC_SCRIPT"
python3 "$SCAN_SCRIPT"

# Re-verify no symlinks were introduced during sync.
SYMLINKS_AFTER="$(find "$REPO_DIR" -path "$REPO_DIR/.git" -prune -o -type l -print)"
if [[ -n "$SYMLINKS_AFTER" ]]; then
  echo "ERROR: forbidden symlink(s) detected after sync:" >&2
  echo "$SYMLINKS_AFTER" >&2
  exit 1
fi

if [[ -n "$(git -C "$REPO_DIR" status --porcelain)" ]]; then
  git -C "$REPO_DIR" add -A

  # Defense in depth: abort if any staged entry is a symlink (mode 120000) or forbidden file.
  STAGED_SYMLINKS="$(git -C "$REPO_DIR" diff --cached --raw | awk '$2 == "120000" {print $NF}')"
  if [[ -n "$STAGED_SYMLINKS" ]]; then
    git -C "$REPO_DIR" reset >/dev/null
    echo "ERROR: symlink(s) staged for commit; aborting:" >&2
    echo "$STAGED_SYMLINKS" >&2
    exit 1
  fi

  FORBIDDEN_STAGED="$(git -C "$REPO_DIR" diff --cached --name-only | grep -Ei '(^|/)(\.env($|\.)|auth\.json$|gateway_state\.json$|channel_directory\.json$|.*-vault\.json$|.*\.(db|db-shm|db-wal|sqlite3?|key|pem|p12)$|whatsapp/)' || true)"
  if [[ -n "$FORBIDDEN_STAGED" ]]; then
    git -C "$REPO_DIR" reset >/dev/null
    echo "ERROR: forbidden file(s) detected in staging area; aborting:" >&2
    echo "$FORBIDDEN_STAGED" >&2
    exit 1
  fi

  STAMP="$(TZ=America/Sao_Paulo date '+%Y-%m-%d %H:%M %Z')"
  git -C "$REPO_DIR" commit -m "chore(sync): auto-sync canonical agent profiles ($STAMP)"
  git -C "$REPO_DIR" push origin main
  echo "sync_hermes_agents: committed and pushed updates to darckware/hermes-agents ($STAMP)."
  exit 0
fi

# Retry pushing if a previous run committed locally but failed to push transiently.
UNPUSHED="$(git -C "$REPO_DIR" rev-list --count origin/main..HEAD 2>/dev/null || echo 0)"
if [[ "$UNPUSHED" -gt 0 ]]; then
  git -C "$REPO_DIR" push origin main
  echo "sync_hermes_agents: pushed $UNPUSHED pending local commit(s) to darckware/hermes-agents."
else
  echo "sync_hermes_agents: no changes detected across canonical agent profiles."
fi

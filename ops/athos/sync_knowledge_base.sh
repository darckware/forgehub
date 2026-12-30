#!/usr/bin/env bash
# Nightly Git check, secret scan, commit, and push of /root/memory/knowledge_base
# to private GitHub repository darckware/hermes-knowledge-base (approved by Marcelo on 2026-12-29).
#
# Governance:
# - Owned by Athos, scheduled via Hermes cron (01:50 BRT, after sync-foundation at 01:40
#   and before offsite-backup-projects at 02:00), visible on ForgeHub -> Crons.
# - Runs kb_secret_scan.py and relies on the mandatory .git/hooks/pre-commit hook
#   (never --no-verify).
set -euo pipefail

REPO_DIR="/root/memory/knowledge_base"
LOCK_FILE="/run/sync_knowledge_base.lock"
SCAN_SCRIPT="/root/.hermes/profiles/athos/scripts/kb_secret_scan.py"
HOOK="$REPO_DIR/.git/hooks/pre-commit"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "sync_knowledge_base: another run is already active; skipping."
  exit 0
fi

if [[ -L "$REPO_DIR" ]] || [[ ! -d "$REPO_DIR/.git" ]]; then
  echo "ERROR: $REPO_DIR must be a non-symlink git repository." >&2
  exit 1
fi

for guarded in "$HOOK" "$SCAN_SCRIPT"; do
  if [[ -L "$guarded" ]] || [[ ! -f "$guarded" ]]; then
    echo "ERROR: required non-symlink file missing: $guarded" >&2
    exit 1
  fi
done
if [[ ! -x "$HOOK" ]]; then
  echo "ERROR: mandatory pre-commit hook is not executable: $HOOK" >&2
  exit 1
fi

SYMLINKS="$(find "$REPO_DIR" -path "$REPO_DIR/.git" -prune -o -type l -print)"
if [[ -n "$SYMLINKS" ]]; then
  echo "ERROR: forbidden symlink(s) detected inside $REPO_DIR:" >&2
  echo "$SYMLINKS" >&2
  exit 1
fi

python3 "$SCAN_SCRIPT"

if [[ -n "$(git -C "$REPO_DIR" status --porcelain)" ]]; then
  git -C "$REPO_DIR" add -A

  STAGED_SYMLINKS="$(git -C "$REPO_DIR" diff --cached --raw | awk '$2 == "120000" {print $NF}')"
  if [[ -n "$STAGED_SYMLINKS" ]]; then
    git -C "$REPO_DIR" reset >/dev/null
    echo "ERROR: symlink(s) staged for commit; aborting:" >&2
    echo "$STAGED_SYMLINKS" >&2
    exit 1
  fi

  FORBIDDEN_STAGED="$(git -C "$REPO_DIR" diff --cached --name-only | grep -Ei '(^|/)(\.env($|\.)|auth\.json$|gateway_state\.json$|channel_directory\.json$|.*-vault\.json$|.*\.(db|db-shm|db-wal|sqlite3?|key|pem|p12)$)' || true)"
  if [[ -n "$FORBIDDEN_STAGED" ]]; then
    git -C "$REPO_DIR" reset >/dev/null
    echo "ERROR: forbidden file(s) detected in staging area; aborting:" >&2
    echo "$FORBIDDEN_STAGED" >&2
    exit 1
  fi

  STAMP="$(TZ=America/Sao_Paulo date '+%Y-%m-%d %H:%M %Z')"
  git -C "$REPO_DIR" commit -m "chore(kb): auto-sync knowledge base ($STAMP)"
  git -C "$REPO_DIR" push origin main
  echo "sync_knowledge_base: committed and pushed updates to darckware/hermes-knowledge-base ($STAMP)."
  exit 0
fi

UNPUSHED="$(git -C "$REPO_DIR" rev-list --count origin/main..HEAD 2>/dev/null || echo 0)"
if [[ "$UNPUSHED" -gt 0 ]]; then
  git -C "$REPO_DIR" push origin main
  echo "sync_knowledge_base: pushed $UNPUSHED pending local commit(s) to darckware/hermes-knowledge-base."
else
  echo "sync_knowledge_base: no changes detected in /root/memory/knowledge_base."
fi

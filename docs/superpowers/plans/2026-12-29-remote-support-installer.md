# ForgeHub Remote Support Installer v1.0 & Script Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the standalone, hybrid-mode **ForgeHub Remote Support Installer v1.0** (`remote-support/` for Windows & Linux with rollbacks, docs, checksums, and tests), integrate it into ForgeHub's **Acesso Remoto** (system scripts with no-machine copy/download `.ps1`/`.sh` + new **Instaladores** sub-tab), and harden all existing Remote Access scripts in the operational sequence and its variations.

**Architecture:** `remote-support/` at the repo root is the single source of truth (mounted `:ro` at `/app/remote-support` in `docker-compose.yml`). `backend/app/core/remote_support.py` validates SHA-256 checksums and serves files/docs via admin-only `/api/v1/remote-support/*` routes while feeding `install-windows.ps1` and `install-linux.sh` directly into `system_scripts.py`. `host_scripts.py` preserves shebangs when rendering parameters, `:render` mints single-use Tailscale auth keys from `TAILSCALE_TAG` when blank and skips RustDesk vault lookups for `somente_tailscale`, and the frontend adds `.ps1`/`.sh` file downloads to `ExecutionComposer` plus the `InstallersPanel` sub-tab.

**Tech Stack:** PowerShell 5.1+/7+, Bash (Ubuntu/Debian/Rocky/Alma/RHEL), FastAPI + SQLAlchemy Async (Python 3.13), React 18 + TypeScript + TanStack Query + Tailwind/shadcn, pytest, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-29-remote-support-installer-design.md`

## Global Constraints

- Work exclusively inside worktree `/root/project/forgehub/.claude/worktrees/remote-support-installer` on branch `feature/remote-support-installer`.
- Never touch production DB (`forgehub_postgres:5433`, db `forgehub`); tests run against isolated `ENVIRONMENT=test` DB (`127.0.0.1:5439`, db `forgehub_test`) or unit tests.
- Never merge, push, or deploy without Marcelo's explicit approval.
- Store `remote-support/installers/windows/install-windows.ps1` and `rollback-windows.ps1` as pure ASCII with LF (`\n`) so Windows PowerShell 5.1 reads them reliably without BOM issues AND `test_system_scripts_render_safely` (no `\r`) passes AND SHA-256 matches exact downloaded bytes.
- Never embed hardcoded secrets in source files; never write Auth Key or password to logs, stdout, stderr, or final report; clear sensitive variables in `finally` (Windows) and `trap EXIT INT TERM` (Linux).
- Linux first-access installer uses `sudo` (Debian/Ubuntu) or `wheel` (RHEL/Rocky/Alma) WITHOUT `NOPASSWD`; existing `darckware` user keeps its existing password on both Windows and Linux.
- `install-windows.ps1` MUST NOT declare a top-level `param(...)` block (so `render_script` variable prelude works cleanly).
- `install-linux.sh` MUST use `#!/usr/bin/env bash` and self-reexec under `bash` if invoked via `sh` on a file.

---

### Task 1: Standalone `remote-support/` Installers & Rollbacks (Windows & Linux)

**Files:**
- Create: `remote-support/VERSION`
- Create: `remote-support/installers/windows/install-windows.ps1`
- Create: `remote-support/installers/linux/install-linux.sh`
- Create: `remote-support/rollback/rollback-windows.ps1`
- Create: `remote-support/rollback/rollback-linux.sh`

**Interfaces:**
- Consumes: optional `$TAILSCALE_AUTHKEY`, `$DARCKWARE_PASSWORD` (PowerShell script/env) and `TAILSCALE_AUTHKEY`, `DARCKWARE_PASSWORD` (Bash vars/env).
- Produces: standalone executable installers and rollback scripts with standardized exit codes (`0`, `10`, `15`, `20`, `30`, `31`, `40`, `50`, `60`, `70`) and backup snapshots.

- [ ] **Step 1:** Create `remote-support/VERSION` containing `1.0.0`.
- [ ] **Step 2:** Write `remote-support/installers/windows/install-windows.ps1` implementing:
  - Hybrid credential capture (script vars / env vars / `Read-Host -AsSecureString`), password complexity check (min 12, upper, lower, digit, symbol), `tskey-` validation, defensive log redaction, `finally` cleanup.
  - Admin privilege check (`10`), OS/arch detection (`amd64`/`arm64`), backup snapshot in `%ProgramData%\Darckware\RemoteSupport\` with restricted ACL (`*S-1-5-32-544:F`, `*S-1-5-18:F`).
  - Official Tailscale MSI download (`pkgs.tailscale.com/stable/tailscale-setup-latest-<arch>.msi`) with timeout + retries, Authenticode check (`Status -eq 'Valid'` and Subject contains `Tailscale Inc.`), silent install (`TS_UNATTENDEDMODE=always`), `Automatic` service, `tailscale up --auth-key=... --unattended=true`, safe `401 Unauthorized` / `already in use by` handler (verifying session does NOT depend on Tailscale before stopping service & `tailscale-ipn`, never killing Windows user sessions, exit `31` with owner-session guidance if persistent).
  - OpenSSH Server + Client via `Add-WindowsCapability`, `sshd` `Automatic` + Running + TCP 22 listen check.
  - `darckware` local user creation (`Darckware - Suporte Tecnico` / `Conta administrativa de suporte remoto`) + SID `S-1-5-32-544` admin membership (preserving password if user already exists and reporting it).
  - `HKLM:\SOFTWARE\OpenSSH\DefaultShell` set to `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe` and verified.
  - Firewall rule `Darckware-SSH-Tailscale` (Inbound, TCP 22, dynamic Tailscale `-InterfaceAlias`, `-RemoteAddress 100.64.0.0/10`, Allow, Profile Any); disable generic `OpenSSH-Server-In-TCP` when active while preserving custom rules and keeping Defender Firewall enabled.
  - Post-install verification & standardized final report distinguishing local vs remote validation.
- [ ] **Step 3:** Write `remote-support/installers/linux/install-linux.sh` (`chmod +x`) implementing:
  - `#!/usr/bin/env bash` + safe `sh`->`bash` re-exec when `$0` is a file, `set -euo pipefail`, root check (`10`), `/etc/os-release` detection (Ubuntu/Debian/Rocky/Alma/RHEL), arch and package manager (`apt-get`/`dnf`/`yum`).
  - Hybrid credential capture (`TAILSCALE_AUTHKEY`, `DARCKWARE_PASSWORD` or `read -r -s`), password complexity check, secret redaction in logs (`chmod 600` under `/var/log/darckware-remote-support/`), `trap cleanup EXIT INT TERM` clearing secrets.
  - Backup snapshot in `/var/backups/darckware-remote-support/`.
  - Official Tailscale install (`curl`/`wget`, installing `curl` if needed), `systemctl enable --now tailscaled`, `tailscale up --auth-key=...` (idempotent if already `Running`), IPv4 + tags capture.
  - OpenSSH Server + Client install, `ssh`/`sshd` enable & start, TCP 22 check (`ss`/`netstat`), ensuring `PermitRootLogin` is not enabled.
  - `darckware` user (`/home/darckware`, `/bin/bash`, normal UID != 0, `sudo` or `wheel`, NO `NOPASSWD`), `chpasswd` via stdin only, preserving credentials if user already exists.
  - Firewall auto-detection (`ufw`, `firewalld`, `nftables`, `iptables`) allowing TCP 22 on `tailscale0` from `100.64.0.0/10` without flushing/disabling firewalls or breaking active admin access.
  - Post-install verification & standardized final report (`sudo/root`, `Bash`, local vs remote validation).
- [ ] **Step 4:** Write `remote-support/rollback/rollback-windows.ps1` and `remote-support/rollback/rollback-linux.sh` (`chmod +x`) restoring backups safely and guarding user removal / tailscale logout behind explicit flags or confirmation.
- [ ] **Step 5:** Verify syntax (`bash -n remote-support/installers/linux/install-linux.sh remote-support/rollback/rollback-linux.sh`) and zero control chars (`\r`) in PowerShell files. Commit.

---

### Task 2: `remote-support/` Documentation, Checksums & Automated Sandbox Tests

**Files:**
- Create: `remote-support/README.md`
- Create: `remote-support/CHANGELOG.md`
- Create: `remote-support/docs/INSTALLATION.md`
- Create: `remote-support/docs/SECURITY.md`
- Create: `remote-support/docs/TROUBLESHOOTING.md`
- Create: `remote-support/docs/ROLLBACK.md`
- Create: `remote-support/tests/linux/test-install-linux.sh`
- Create: `remote-support/tests/windows/test-install-windows.ps1`
- Create: `remote-support/checksums.sha256`

**Interfaces:**
- Produces: verified `checksums.sha256` covering the 4 distributed scripts, complete docs, and passing Linux sandbox test suite.

- [ ] **Step 1:** Write `README.md`, `CHANGELOG.md`, and the 4 docs under `remote-support/docs/`.
- [ ] **Step 2:** Write `remote-support/tests/linux/test-install-linux.sh` (executable) using a temporary mock-bin `PATH` sandbox and test overrides (`RS_ROOT_DIR`, `RS_LOG_DIR`, `RS_BACKUP_DIR`, `RS_ALLOW_NON_ROOT=1` ONLY for sandbox test mode or `RS_MOCK_EUID=0`? Wait — NEVER weaken production root check via env var! Instead test root check failure directly as non-root if applicable, or since we run as root in container, test against isolated temp dirs/mock binaries in `$TMPDIR` while preserving real `id -u` check!). Verify: fresh install, password policy rejection, idempotent reinstall, existing `darckware` password preservation, UFW/firewalld/nftables/iptables handling, zero secrets in logs/stdout, and `rollback-linux.sh` execution.
- [ ] **Step 3:** Write `remote-support/tests/windows/test-install-windows.ps1` validating PowerShell syntax/AST (when run on Windows/pwsh) and structural invariants.
- [ ] **Step 4:** Generate `remote-support/checksums.sha256` via `sha256sum` relative to `remote-support/` and verify with `(cd remote-support && sha256sum -c checksums.sha256)`.
- [ ] **Step 5:** Run `bash remote-support/tests/linux/test-install-linux.sh` and `sha256sum -c`. Commit.

---

### Task 3: Backend Remote Support Module, API Routes & `docker-compose.yml` Mount

**Files:**
- Create: `backend/app/core/remote_support.py`
- Create: `backend/app/api/schemas/remote_support.py`
- Create: `backend/app/api/routes/remote_support.py`
- Modify: `backend/app/main.py` (register `remote_support.router`)
- Modify: `docker-compose.yml` (add `./remote-support:/app/remote-support:ro` mount)
- Test: `backend/app/tests/test_remote_support.py`

**Interfaces:**
- Produces:
  - `load_installer_script(platform: str) -> str`
  - `GET /api/v1/remote-support/info`
  - `GET /api/v1/remote-support/files/{file_key}`
  - `GET /api/v1/remote-support/docs/{doc_key}`

- [ ] **Step 1:** Write failing unit/API tests in `backend/app/tests/test_remote_support.py` covering `remote_support` loader, SHA-256 verification, static assertions on `install-windows.ps1` & `install-linux.sh` & rollback scripts, admin-only RBAC on `/api/v1/remote-support/*`, allowlist 404 on unknown keys, and download headers (`Content-Disposition`, `X-Content-SHA256`).
- [ ] **Step 2:** Run pytest on `test_remote_support.py` to verify failure.
- [ ] **Step 3:** Implement `backend/app/core/remote_support.py`, `backend/app/api/schemas/remote_support.py`, `backend/app/api/routes/remote_support.py`, wire into `backend/app/main.py`, and add read-only mount in `docker-compose.yml`.
- [ ] **Step 4:** Run pytest on `test_remote_support.py` and `ruff check app`. Commit.

---

### Task 4: Script Engine Fixes (`render_script`, `:render`, `prepare_script_run`) & System/Enrollment/Preparation Script Hardening

**Files:**
- Modify: `backend/app/core/host_scripts.py` (`render_script` preserves leading `#!...` shebang)
- Modify: `backend/app/api/routes/host_execution.py` (`prepare_script_run` skips RustDesk vault secrets when `COMPONENTES == "somente_tailscale"`)
- Modify: `backend/app/api/routes/host_script.py` (`render_script_text` optionally mints single-use Tailscale auth key when `TAILSCALE_AUTHKEY` is empty and `TAILSCALE_TAG` is set)
- Modify: `backend/app/core/system_scripts.py` (add `remote_support_installer:windows` & `:linux` loaded from `remote-support/`; add `_WIN_REQUIRE_ADMIN` to all mutating Windows scripts; harden `_SH_PRELUDE`, `tailscale_install:windows` with MSI Authenticode + 401 handler, `_SH_TAILSCALE_UP`, `tailscale_adjust:linux`, `_SH_RUSTDESK_SETUP`)
- Modify: `backend/app/core/script_assets/diagnose_ssh.ps1` (include `Darckware-SSH-Tailscale`)
- Modify: `backend/app/core/script_assets/diagnose_ssh.sh` (include read-only `nftables`/`iptables` inspection)
- Modify: `backend/app/core/host_enrollment.py` (Admin check, MSI Authenticode, 401 handler, `OpenSSH.Client`, Tailscale interface firewall on Windows; `curl`/`wget`, `tailscaled`, `openssh-client`, `yum`, multi-firewall on Linux)
- Modify: `backend/app/core/host_preparation.py` (Admin check & `OpenSSH.Client` on Windows; `yum` and `firewalld`/`nftables`/`iptables` on Linux)
- Test: `backend/app/tests/test_system_scripts.py`, `backend/app/tests/test_host_scripts.py`, `backend/app/tests/test_host_enrollment.py`, `backend/app/tests/test_host_preparation.py`

- [ ] **Step 1:** Add failing tests for shebang preservation in `render_script`, `remote_support_installer:windows/linux` system scripts, `:render` auto auth-key minting via tag, `somente_tailscale` not requiring `RUSTDESK_SERVER`, `_WIN_REQUIRE_ADMIN` on mutating Windows scripts, `_SH_PRELUDE` check, `Darckware-SSH-Tailscale` in `diagnose_ssh.ps1`, and `host_enrollment`/`host_preparation` hardening.
- [ ] **Step 2:** Run pytest on those test files to confirm failures.
- [ ] **Step 3:** Implement the fixes in `host_scripts.py`, `host_execution.py`, `host_script.py`, `system_scripts.py`, `diagnose_ssh.{ps1,sh}`, `host_enrollment.py`, and `host_preparation.py`.
- [ ] **Step 4:** Run all affected backend tests + `ruff check app` and verify 100% pass. Commit.

---

### Task 5: Frontend Remote Access Integration (Download `.ps1`/`.sh` Without Machine + `Instaladores` Sub-tab)

**Files:**
- Create: `frontend/src/hooks/useRemoteSupport.ts`
- Create: `frontend/src/pages/remote-access/InstallersPanel.tsx`
- Create: `frontend/src/pages/remote-access/InstallersPanel.test.tsx`
- Modify: `frontend/src/hooks/useExecutionComposerViewModel.ts` (support `renderAndDownload` / `renderedFilename` / `hasFilledSecrets` / `initialSystem` supporting `remote_support_installer`)
- Modify: `frontend/src/pages/remote-access/ExecutionComposer.tsx` (add **Baixar `.ps1`/`.sh`** button, clear hint when 0 machines selected, secret warning banner when rendered with secrets, dynamic shell instruction instead of hardcoded `ingressar.sh`)
- Modify: `frontend/src/pages/remote-access/index.tsx` (add `installers` sub-tab under `Scripts e execuções` wired to `?sub=installers`, and quick shortcut to open `Executar` with `remote_support_installer` for Windows or Linux)
- Modify: `frontend/src/i18n/locales/pt-BR/remoteAccess.json`, `en/remoteAccess.json`, `es/remoteAccess.json`
- Test: `frontend/src/pages/remote-access/ExecutionComposer.test.tsx`, `frontend/src/pages/remote-access/index.test.tsx`, `frontend/src/pages/remote-access/InstallersPanel.test.tsx`

- [ ] **Step 1:** Write failing frontend tests in `InstallersPanel.test.tsx` and extend `ExecutionComposer.test.tsx` and `index.test.tsx`.
- [ ] **Step 2:** Implement `useRemoteSupport.ts`, `InstallersPanel.tsx`, updates to `useExecutionComposerViewModel.ts`, `ExecutionComposer.tsx`, `index.tsx`, and i18n JSON files (`pt-BR`, `en`, `es`).
- [ ] **Step 3:** Run Vitest (`npm test`) and production build (`npm run build`) to verify zero TS/build errors and all tests passing. Commit.

---

### Task 6: Full Verification, Visual Responsive Check (`390px` & `1440px`) & Independent Security Review

- [ ] **Step 1:** Run full backend targeted + regression pytest suite against isolated test DB (`ENVIRONMENT=test`), `ruff check app`, `bash remote-support/tests/linux/test-install-linux.sh`, `(cd remote-support && sha256sum -c checksums.sha256)`, `npm test`, and `npm run build`.
- [ ] **Step 2:** Verify UI responsiveness at `390px` and `1440px` (or inspect rendered layout with Playwright/headless browser if available).
- [ ] **Step 3:** Dispatch an independent read-only security & code reviewer subagent to audit every script, API route, credential handling path, firewall rule, 401 handler, and Mission v1.0 acceptance criterion. Address any findings and re-verify before reporting final status.

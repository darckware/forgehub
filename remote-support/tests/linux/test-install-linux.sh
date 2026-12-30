#!/usr/bin/env bash
# ==============================================================================
# Isolated sandbox test suite for install-linux.sh and rollback-linux.sh
# Uses temporary mock binaries on PATH and temp log/backup dirs; never mutates
# host users, firewall, Tailscale, or SSH configuration.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
INSTALLER="${ROOT_DIR}/installers/linux/install-linux.sh"
ROLLBACK="${ROOT_DIR}/rollback/rollback-linux.sh"

FAILURES=0
PASSES=0

assert_eq() {
    local actual="$1" expected="$2" msg="$3"
    if [ "$actual" = "$expected" ]; then
        PASSES=$((PASSES + 1))
        printf '[PASS] %s\n' "$msg"
    else
        FAILURES=$((FAILURES + 1))
        printf '[FAIL] %s (expected=%s actual=%s)\n' "$msg" "$expected" "$actual" >&2
    fi
}

assert_contains() {
    local haystack="$1" needle="$2" msg="$3"
    if printf '%s' "$haystack" | grep -qF "$needle"; then
        PASSES=$((PASSES + 1))
        printf '[PASS] %s\n' "$msg"
    else
        FAILURES=$((FAILURES + 1))
        printf '[FAIL] %s (missing: %s)\n' "$msg" "$needle" >&2
    fi
}

assert_not_contains() {
    local haystack="$1" needle="$2" msg="$3"
    if ! printf '%s' "$haystack" | grep -qF "$needle"; then
        PASSES=$((PASSES + 1))
        printf '[PASS] %s\n' "$msg"
    else
        FAILURES=$((FAILURES + 1))
        printf '[FAIL] %s (unexpectedly found: %s)\n' "$msg" "$needle" >&2
    fi
}

make_sandbox() {
    local sb="$1"
    local os_id="$2"
    local fw_engine="$3"
    mkdir -p "$sb/bin" "$sb/state" "$sb/log" "$sb/backup" "$sb/etc"

    if [ "$os_id" = "ubuntu" ]; then
        cat > "$sb/etc/os-release" <<'EOF'
ID=ubuntu
PRETTY_NAME="Ubuntu 24.04.1 LTS"
EOF
    else
        cat > "$sb/etc/os-release" <<'EOF'
ID=rocky
PRETTY_NAME="Rocky Linux 9.4"
ID_LIKE="rhel centos fedora"
EOF
    fi
    touch "$sb/etc/sshd_config"

    # Mock id (returns root uid 0 for current shell, and simulated darckware user)
    cat > "$sb/bin/id" <<'EOF'
#!/usr/bin/env bash
if [ "$#" -eq 1 ] && [ "$1" = "-u" ]; then
    echo "${MOCK_EUID:-0}"
    exit 0
fi
if [ "$1" = "-u" ] && [ "$2" = "darckware" ]; then
    [ -f "$MOCK_STATE/user_exists" ] || exit 1
    echo "1001"
    exit 0
fi
if [ "$1" = "-nG" ] && [ "$2" = "darckware" ]; then
    [ -f "$MOCK_STATE/user_exists" ] || exit 1
    cat "$MOCK_STATE/user_groups" 2>/dev/null || echo "darckware"
    exit 0
fi
if [ "$1" = "darckware" ]; then
    [ -f "$MOCK_STATE/user_exists" ] || exit 1
    echo "uid=1001(darckware)"
    exit 0
fi
exec /usr/bin/id "$@"
EOF

    cat > "$sb/bin/getent" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = "group" ] && { [ "$2" = "sudo" ] || [ "$2" = "wheel" ]; }; then
    echo "$2:x:27:"
    exit 0
fi
if [ "$1" = "passwd" ] && [ "$2" = "darckware" ]; then
    [ -f "$MOCK_STATE/user_exists" ] || exit 1
    echo "darckware:x:1001:1001:Darckware - Suporte Tecnico:/home/darckware:/bin/bash"
    exit 0
fi
exec /usr/bin/getent "$@"
EOF

    cat > "$sb/bin/useradd" <<'EOF'
#!/usr/bin/env bash
echo "useradd $*" >> "$MOCK_STATE/calls.log"
touch "$MOCK_STATE/user_exists"
echo "darckware" > "$MOCK_STATE/user_groups"
EOF

    cat > "$sb/bin/usermod" <<'EOF'
#!/usr/bin/env bash
echo "usermod $*" >> "$MOCK_STATE/calls.log"
if [ "$1" = "-aG" ]; then
    cur="$(cat "$MOCK_STATE/user_groups" 2>/dev/null || echo darckware)"
    echo "$cur $2" > "$MOCK_STATE/user_groups"
fi
EOF

    cat > "$sb/bin/userdel" <<'EOF'
#!/usr/bin/env bash
echo "userdel $*" >> "$MOCK_STATE/calls.log"
rm -f "$MOCK_STATE/user_exists" "$MOCK_STATE/user_groups"
EOF

    cat > "$sb/bin/chpasswd" <<'EOF'
#!/usr/bin/env bash
read -r line
echo "chpasswd called for ${line%%:*}" >> "$MOCK_STATE/calls.log"
touch "$MOCK_STATE/password_set"
EOF

    cat > "$sb/bin/sudo" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

    cat > "$sb/bin/apt-get" <<'EOF'
#!/usr/bin/env bash
echo "apt-get $*" >> "$MOCK_STATE/calls.log"
EOF

    cat > "$sb/bin/dnf" <<'EOF'
#!/usr/bin/env bash
echo "dnf $*" >> "$MOCK_STATE/calls.log"
EOF

    cat > "$sb/bin/sshd" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

    cat > "$sb/bin/ssh" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

    cat > "$sb/bin/ss" <<'EOF'
#!/usr/bin/env bash
echo "LISTEN 0 128 0.0.0.0:22 0.0.0.0:*"
EOF

    cat > "$sb/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
echo "systemctl $*" >> "$MOCK_STATE/calls.log"
case "$1" in
    list-unit-files)
        echo "ssh.service enabled"
        ;;
    enable|is-active|is-enabled)
        exit 0
        ;;
esac
EOF

    cat > "$sb/bin/tailscale" <<'EOF'
#!/usr/bin/env bash
case "$1" in
    status)
        if [ -f "$MOCK_STATE/ts_running" ]; then
            echo '{"BackendState":"Running","Self":{"Tags":["tag:cliente-users"]}}'
        else
            echo '{"BackendState":"NeedsLogin","Self":{"Tags":[]}}'
        fi
        ;;
    up)
        echo "tailscale up $*" >> "$MOCK_STATE/calls.log"
        case "$*" in
            *--auth-key=file:*) ;;
            *) echo "ERROR: raw auth key passed on argv!" >&2; exit 99 ;;
        esac
        touch "$MOCK_STATE/ts_running"
        ;;
    ip)
        echo "100.64.10.25"
        ;;
    logout)
        echo "tailscale logout" >> "$MOCK_STATE/calls.log"
        rm -f "$MOCK_STATE/ts_running"
        ;;
esac
EOF

    if [ "$fw_engine" = "ufw" ]; then
        cat > "$sb/bin/ufw" <<'EOF'
#!/usr/bin/env bash
echo "ufw $*" >> "$MOCK_STATE/calls.log"
if [ "$1" = "status" ]; then
    echo "Status: active"
    if [ -f "$MOCK_STATE/ufw_rule" ]; then
        echo "22/tcp on tailscale0 ALLOW IN 100.64.0.0/10 # Darckware-SSH-Tailscale"
    fi
elif [ "$1" = "allow" ]; then
    touch "$MOCK_STATE/ufw_rule"
elif [ "$1" = "delete" ]; then
    rm -f "$MOCK_STATE/ufw_rule"
fi
EOF
    elif [ "$fw_engine" = "firewalld" ]; then
        cat > "$sb/bin/ufw" <<'EOF'
#!/usr/bin/env bash
echo "Status: inactive"
EOF
        cat > "$sb/bin/firewall-cmd" <<'EOF'
#!/usr/bin/env bash
echo "firewall-cmd $*" >> "$MOCK_STATE/calls.log"
case "$1" in
    --state) echo "running" ;;
    --get-zone-of-interface=*)
        if [ -f "$MOCK_STATE/fwd_zone_bound" ]; then
            echo "darckware-tailscale"
            exit 0
        else
            echo "no zone"
            exit 2
        fi
        ;;
    --get-default-zone) echo "public" ;;
    --get-zones)
        if [ -f "$MOCK_STATE/fwd_zone_created" ]; then
            echo "public darckware-tailscale"
        else
            echo "public"
        fi
        ;;
    --list-all) echo "public (active)" ;;
    --permanent)
        case "$*" in
            *--get-zones*)
                if [ -f "$MOCK_STATE/fwd_zone_created" ]; then echo "public darckware-tailscale"; else echo "public"; fi
                ;;
            *--new-zone=darckware-tailscale*) touch "$MOCK_STATE/fwd_zone_created" ;;
            *--add-interface=tailscale0*) touch "$MOCK_STATE/fwd_zone_bound" ;;
            *--add-rich-rule*) touch "$MOCK_STATE/fwd_rule" ;;
            *--remove-rich-rule*) rm -f "$MOCK_STATE/fwd_rule" ;;
        esac
        ;;
    --reload) exit 0 ;;
    --zone=*)
        [ -f "$MOCK_STATE/fwd_rule" ] && exit 0 || exit 1
        ;;
esac
EOF
    elif [ "$fw_engine" = "nftables" ]; then
        cat > "$sb/bin/ufw" <<'EOF'
#!/usr/bin/env bash
echo "Status: inactive"
EOF
        cat > "$sb/bin/firewall-cmd" <<'EOF'
#!/usr/bin/env bash
echo "not running"
exit 1
EOF
        cat > "$sb/bin/nft" <<'EOF'
#!/usr/bin/env bash
echo "nft $*" >> "$MOCK_STATE/calls.log"
case "$1" in
    list)
        if [ "$2" = "tables" ]; then
            echo "table inet filter"
        elif [ "$2" = "table" ] && [ -f "$MOCK_STATE/nft_rule" ]; then
            echo 'iifname "tailscale0" ip saddr 100.64.0.0/10 tcp dport 22 accept'
        fi
        ;;
    -f)
        cat >/dev/null
        touch "$MOCK_STATE/nft_rule"
        ;;
    delete)
        rm -f "$MOCK_STATE/nft_rule"
        ;;
esac
EOF
    fi

    chmod +x "$sb/bin/"*
}

TMP_ROOT="$(mktemp -d /tmp/darckware-rs-test.XXXXXX)"
trap 'rm -rf "$TMP_ROOT"' EXIT

# Test 1: Non-root fails with exit code 10
SB1="$TMP_ROOT/t1"
make_sandbox "$SB1" ubuntu ufw
set +e
OUT1="$(PATH="$SB1/bin:/usr/bin:/bin" MOCK_STATE="$SB1/state" MOCK_EUID=1000 \
    RS_LOG_DIR="$SB1/log" RS_BACKUP_DIR="$SB1/backup" RS_OS_RELEASE_FILE="$SB1/etc/os-release" RS_SSHD_CONFIG_FILE="$SB1/etc/sshd_config" \
    bash "$INSTALLER" 2>&1)"
CODE1=$?
set -e
assert_eq "$CODE1" "10" "Non-root exits with code 10"

# Test 2: Weak password rejected with exit code 20
SB2="$TMP_ROOT/t2"
make_sandbox "$SB2" ubuntu ufw
set +e
OUT2="$(PATH="$SB2/bin:/usr/bin:/bin" MOCK_STATE="$SB2/state" \
    RS_LOG_DIR="$SB2/log" RS_BACKUP_DIR="$SB2/backup" RS_OS_RELEASE_FILE="$SB2/etc/os-release" RS_SSHD_CONFIG_FILE="$SB2/etc/sshd_config" \
    TAILSCALE_AUTHKEY="tskey-auth-valid123456" DARCKWARE_PASSWORD="weak" \
    bash "$INSTALLER" 2>&1)"
CODE2=$?
set -e
assert_eq "$CODE2" "20" "Weak password rejected with code 20"

# Test 3: Fresh Ubuntu + UFW hybrid install (pre-filled secrets) + zero secret leaks + rollback
SB3="$TMP_ROOT/t3"
make_sandbox "$SB3" ubuntu ufw
SECRET_KEY="tskey-auth-SUPERSECRET999"
SECRET_PW="Str0ng!Pass#2026"
OUT3="$(PATH="$SB3/bin:/usr/bin:/bin" MOCK_STATE="$SB3/state" \
    RS_LOG_DIR="$SB3/log" RS_BACKUP_DIR="$SB3/backup" RS_OS_RELEASE_FILE="$SB3/etc/os-release" RS_SSHD_CONFIG_FILE="$SB3/etc/sshd_config" \
    TAILSCALE_AUTHKEY="$SECRET_KEY" DARCKWARE_PASSWORD="$SECRET_PW" \
    bash "$INSTALLER" 2>&1)"
assert_contains "$OUT3" "RESULTADO: INSTALACAO CONCLUIDA" "Ubuntu fresh install reports success"
assert_contains "$OUT3" "Privilegios.............: sudo/root" "Linux report shows sudo/root"
assert_contains "$OUT3" "Shell padrao............: Bash" "Linux report shows Bash"
assert_contains "$OUT3" "ssh darckware@100.64.10.25" "Linux report prints ssh access command"
assert_contains "$OUT3" "tag:cliente-users" "Linux report prints Tailscale tags"
assert_not_contains "$OUT3" "$SECRET_KEY" "Auth key never appears in stdout"
assert_not_contains "$OUT3" "$SECRET_PW" "Password never appears in stdout"
LOG3="$(cat "$SB3/log/"*.log)"
assert_not_contains "$LOG3" "$SECRET_KEY" "Auth key never appears in log file"
assert_not_contains "$LOG3" "$SECRET_PW" "Password never appears in log file"
assert_eq "$([ -f "$SB3/state/password_set" ] && echo yes || echo no)" "yes" "New darckware user received password via chpasswd"

# Test 4: Idempotent reinstall preserves existing darckware password (does NOT call chpasswd again)
rm -f "$SB3/state/password_set"
OUT4="$(PATH="$SB3/bin:/usr/bin:/bin" MOCK_STATE="$SB3/state" \
    RS_LOG_DIR="$SB3/log" RS_BACKUP_DIR="$SB3/backup" RS_OS_RELEASE_FILE="$SB3/etc/os-release" RS_SSHD_CONFIG_FILE="$SB3/etc/sshd_config" \
    TAILSCALE_AUTHKEY="$SECRET_KEY" DARCKWARE_PASSWORD="Another!Pass#2026" \
    bash "$INSTALLER" 2>&1)"
assert_contains "$OUT4" "ja existia (senha preservada)" "Reinstall reports existing user password preserved"
assert_eq "$([ -f "$SB3/state/password_set" ] && echo yes || echo no)" "no" "Reinstall did NOT overwrite existing password"

# Test 5: Rollback removes UFW rule and respects backup metadata
OUT5="$(PATH="$SB3/bin:/usr/bin:/bin" MOCK_STATE="$SB3/state" \
    RS_BACKUP_DIR="$SB3/backup" \
    bash "$ROLLBACK" 2>&1)"
assert_contains "$OUT5" "ROLLBACK CONCLUIDO" "Linux rollback completes cleanly"
assert_eq "$([ -f "$SB3/state/ufw_rule" ] && echo yes || echo no)" "no" "Rollback removed UFW rule"

# Test 6: Rocky Linux + firewalld + wheel group + invoked via `sh` (auto-reexec to bash)
SB6="$TMP_ROOT/t6"
make_sandbox "$SB6" rocky firewalld
OUT6="$(PATH="$SB6/bin:/usr/bin:/bin" MOCK_STATE="$SB6/state" \
    RS_LOG_DIR="$SB6/log" RS_BACKUP_DIR="$SB6/backup" RS_OS_RELEASE_FILE="$SB6/etc/os-release" RS_SSHD_CONFIG_FILE="$SB6/etc/sshd_config" \
    TAILSCALE_AUTHKEY="tskey-auth-RockyTest123" DARCKWARE_PASSWORD="Rocky!Pass#2026" \
    sh "$INSTALLER" 2>&1)"
assert_contains "$OUT6" "OK (firewalld / zona darckware-tailscale)" "Rocky Linux handles firewalld 'no zone' exit 2 and isolates tailscale0 in darckware-tailscale zone"
assert_contains "$(cat "$SB6/state/user_groups")" "wheel" "Rocky Linux adds darckware to wheel group"

# Test 7: Debian + nftables + rollback
SB7="$TMP_ROOT/t7"
make_sandbox "$SB7" ubuntu nftables
OUT7="$(PATH="$SB7/bin:/usr/bin:/bin" MOCK_STATE="$SB7/state" \
    RS_LOG_DIR="$SB7/log" RS_BACKUP_DIR="$SB7/backup" RS_OS_RELEASE_FILE="$SB7/etc/os-release" RS_SSHD_CONFIG_FILE="$SB7/etc/sshd_config" \
    TAILSCALE_AUTHKEY="tskey-auth-NftTest12345" DARCKWARE_PASSWORD="Nft!Pass#2026" \
    bash "$INSTALLER" 2>&1)"
assert_contains "$OUT7" "OK (nftables / tailscale0)" "Linux configures dedicated nftables table"
OUT7_RB="$(PATH="$SB7/bin:/usr/bin:/bin" MOCK_STATE="$SB7/state" \
    RS_BACKUP_DIR="$SB7/backup" \
    bash "$ROLLBACK" 2>&1)"
assert_contains "$OUT7_RB" "ROLLBACK CONCLUIDO" "nftables rollback completes"
assert_eq "$([ -f "$SB7/state/nft_rule" ] && echo yes || echo no)" "no" "Rollback deleted nftables table"

printf '\nSummary: %d passed, %d failed\n' "$PASSES" "$FAILURES"
[ "$FAILURES" -eq 0 ]

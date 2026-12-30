#!/usr/bin/env bash
# ==============================================================================
# DARCKWARE - REMOTE SUPPORT INSTALLER (Linux) v1.0.0
# Standalone, idempotent provisioning: Tailscale + OpenSSH + darckware + Firewall
# Supported: Ubuntu, Debian, Rocky Linux, AlmaLinux, Red Hat Enterprise Linux
# ==============================================================================

# Re-execute under bash if invoked via POSIX sh (e.g. `sudo sh install-linux.sh`)
if [ -z "${BASH_VERSION:-}" ]; then
    if [ -f "$0" ] && command -v bash >/dev/null 2>&1; then
        exec bash "$0" "$@"
    fi
    echo "[ERRO] Salve este instalador em arquivo e execute com bash: sudo bash install-linux.sh" >&2
    exit 15
fi

set -euo pipefail
export PATH="${PATH:-}:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

INSTALLER_VERSION="1.0.0"
TARGET_USER="darckware"
TARGET_HOME="/home/darckware"
TARGET_SHELL="/bin/bash"
TARGET_GECOS="Darckware - Suporte Tecnico"
TAILNET_CIDR="100.64.0.0/10"
FIREWALL_COMMENT="Darckware-SSH-Tailscale"

RS_LOG_DIR="${RS_LOG_DIR:-/var/log/darckware-remote-support}"
RS_BACKUP_DIR="${RS_BACKUP_DIR:-/var/backups/darckware-remote-support}"
RS_OS_RELEASE_FILE="${RS_OS_RELEASE_FILE:-/etc/os-release}"
RS_SSHD_CONFIG_FILE="${RS_SSHD_CONFIG_FILE:-/etc/ssh/sshd_config}"

TIMESTAMP="$(date '+%Y%m%d-%H%M%S')"
LOG_FILE="${RS_LOG_DIR}/install-${TIMESTAMP}.log"
BACKUP_DIR="${RS_BACKUP_DIR}/backup-${TIMESTAMP}"
INITIAL_BACKUP_LINK="${RS_BACKUP_DIR}/initial"
LATEST_BACKUP_LINK="${RS_BACKUP_DIR}/latest"
LOG_READY=0

AUTH_KEY=""
USER_PASSWORD=""
TMP_FILES=()

cleanup() {
    local f
    if [ "${#TMP_FILES[@]}" -gt 0 ]; then
        for f in "${TMP_FILES[@]}"; do
            [ -n "$f" ] && rm -rf "$f" 2>/dev/null || true
        done
    fi
    AUTH_KEY=""
    USER_PASSWORD=""
    TAILSCALE_AUTHKEY=""
    DARCKWARE_PASSWORD=""
    unset AUTH_KEY USER_PASSWORD TAILSCALE_AUTHKEY DARCKWARE_PASSWORD
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

sanitize_text() {
    local text="$1"
    text="$(printf '%s' "$text" | sed -E 's/tskey-[A-Za-z0-9_-]+/[REDACTED_AUTH_KEY]/g')"
    if [ -n "${AUTH_KEY:-}" ]; then
        text="${text//"$AUTH_KEY"/[REDACTED_AUTH_KEY]}"
    fi
    if [ -n "${USER_PASSWORD:-}" ]; then
        text="${text//"$USER_PASSWORD"/[REDACTED]}"
    fi
    printf '%s' "$text"
}

log_msg() {
    local level="$1"
    shift
    local msg
    msg="$(sanitize_text "$*")"
    if [ "$LOG_READY" -eq 1 ]; then
        printf '[%s] [%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$level" "$msg" >> "$LOG_FILE" 2>/dev/null || true
    fi
}

step() {
    local msg
    msg="$(sanitize_text "$*")"
    printf '[*] %s\n' "$msg"
    log_msg "INFO" "$msg"
}

warn() {
    local msg
    msg="$(sanitize_text "$*")"
    printf '[!] %s\n' "$msg" >&2
    log_msg "WARN" "$msg"
}

fail() {
    local code="$1"
    shift
    local msg
    msg="$(sanitize_text "$*")"
    printf '[ERRO] %s\n' "$msg" >&2
    log_msg "ERROR" "$msg"
    exit "$code"
}

init_dirs() {
    mkdir -p "$RS_LOG_DIR" "$BACKUP_DIR"
    chmod 700 "$RS_LOG_DIR" "$RS_BACKUP_DIR" "$BACKUP_DIR"
    touch "$LOG_FILE"
    chmod 600 "$LOG_FILE"
    LOG_READY=1
}

validate_auth_key() {
    local key="$1"
    [[ "$key" =~ ^tskey-[A-Za-z0-9_-]{8,}$ ]]
}

validate_password_complexity() {
    local pw="$1"
    [ "${#pw}" -ge 12 ] || return 1
    printf '%s' "$pw" | LC_ALL=C grep -q '[A-Z]' || return 1
    printf '%s' "$pw" | LC_ALL=C grep -q '[a-z]' || return 1
    printf '%s' "$pw" | LC_ALL=C grep -q '[0-9]' || return 1
    printf '%s' "$pw" | LC_ALL=C grep -q '[^A-Za-z0-9]' || return 1
    # Reject newlines/control chars
    ! printf '%s' "$pw" | LC_ALL=C grep -q '[[:cntrl:]]' || return 1
    return 0
}

is_tailnet_ipv4() {
    local ip="$1"
    [[ "$ip" =~ ^100\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}$ ]]
}

detect_os() {
    OS_ID="unknown"
    OS_PRETTY="Linux"
    OS_FAMILY="unknown"
    PKG_MANAGER=""
    ADMIN_GROUP=""

    if [ -r "$RS_OS_RELEASE_FILE" ]; then
        OS_ID="$({ grep -E '^ID=' "$RS_OS_RELEASE_FILE" || true; } | head -n1 | cut -d= -f2- | tr -d '"'\''')"
        OS_PRETTY="$({ grep -E '^PRETTY_NAME=' "$RS_OS_RELEASE_FILE" || true; } | head -n1 | cut -d= -f2- | tr -d '"'\''')"
        OS_ID_LIKE="$({ grep -E '^ID_LIKE=' "$RS_OS_RELEASE_FILE" || true; } | head -n1 | cut -d= -f2- | tr -d '"'\''')"
    else
        OS_ID_LIKE=""
    fi
    [ -n "$OS_ID" ] || OS_ID="unknown"
    [ -n "$OS_PRETTY" ] || OS_PRETTY="Linux"

    case "$OS_ID" in
        ubuntu|debian)
            OS_FAMILY="debian"
            ADMIN_GROUP="sudo"
            ;;
        rocky|almalinux|rhel)
            OS_FAMILY="rhel"
            ADMIN_GROUP="wheel"
            ;;
        *)
            case " $OS_ID_LIKE " in
                *" debian "*|*" ubuntu "*)
                    OS_FAMILY="debian"
                    ADMIN_GROUP="sudo"
                    warn "Distribuicao '$OS_ID' detectada como derivada de Debian/Ubuntu; prosseguindo em modo compativel."
                    ;;
                *" rhel "*|*" fedora "*|*" centos "*)
                    OS_FAMILY="rhel"
                    ADMIN_GROUP="wheel"
                    warn "Distribuicao '$OS_ID' detectada como derivada de RHEL; prosseguindo em modo compativel."
                    ;;
                *)
                    fail 15 "Distribuicao Linux nao suportada: ${OS_ID:-desconhecida}. Suportadas: Ubuntu, Debian, Rocky, AlmaLinux, RHEL."
                    ;;
            esac
            ;;
    esac

    if [ "$OS_FAMILY" = "debian" ] && command -v apt-get >/dev/null 2>&1; then
        PKG_MANAGER="apt"
    elif [ "$OS_FAMILY" = "rhel" ] && command -v dnf >/dev/null 2>&1; then
        PKG_MANAGER="dnf"
    elif [ "$OS_FAMILY" = "rhel" ] && command -v yum >/dev/null 2>&1; then
        PKG_MANAGER="yum"
    else
        fail 15 "Gerenciador de pacotes compativel (apt-get/dnf/yum) nao encontrado."
    fi
}

pkg_install() {
    case "$PKG_MANAGER" in
        apt)
            DEBIAN_FRONTEND=noninteractive apt-get update -qq
            DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$@"
            ;;
        dnf)
            dnf install -y -q "$@"
            ;;
        yum)
            yum install -y -q "$@"
            ;;
    esac
}

download_to_file() {
    local url="$1"
    local dest="$2"
    local attempt=1
    while [ "$attempt" -le 3 ]; do
        if command -v curl >/dev/null 2>&1; then
            if curl -fsSL --connect-timeout 20 --max-time 120 "$url" -o "$dest"; then
                [ -s "$dest" ] && return 0
            fi
        elif command -v wget >/dev/null 2>&1; then
            if wget -q --timeout=20 -O "$dest" "$url"; then
                [ -s "$dest" ] && return 0
            fi
        else
            step "Instalando curl para download seguro de fontes oficiais..."
            pkg_install curl
            continue
        fi
        warn "Falha ao baixar $url (tentativa $attempt de 3)."
        sleep $((attempt * 3))
        attempt=$((attempt + 1))
    done
    return 1
}

save_backup() {
    local user_existed="false"
    id "$TARGET_USER" >/dev/null 2>&1 && user_existed="true"
    local ts_existed="false"
    command -v tailscale >/dev/null 2>&1 && ts_existed="true"
    local ssh_existed="false"
    (command -v sshd >/dev/null 2>&1 || [ -x /usr/sbin/sshd ]) && ssh_existed="true"

    cat > "${BACKUP_DIR}/metadata.env" <<EOF
VERSION=${INSTALLER_VERSION}
TIMESTAMP=${TIMESTAMP}
HOSTNAME=$(hostname 2>/dev/null || echo unknown)
OS_ID=${OS_ID}
OS_FAMILY=${OS_FAMILY}
USER_EXISTED=${user_existed}
TAILSCALE_EXISTED=${ts_existed}
SSH_EXISTED=${ssh_existed}
FIREWALL_ENGINE=none
EOF
    chmod 600 "${BACKUP_DIR}/metadata.env"

    if [ -r "$RS_SSHD_CONFIG_FILE" ]; then
        cp -p "$RS_SSHD_CONFIG_FILE" "${BACKUP_DIR}/sshd_config.bak" 2>/dev/null || true
    fi
    if command -v ufw >/dev/null 2>&1; then
        ufw status numbered > "${BACKUP_DIR}/ufw-status.bak" 2>/dev/null || true
    fi
    if command -v firewall-cmd >/dev/null 2>&1; then
        firewall-cmd --list-all > "${BACKUP_DIR}/firewalld.bak" 2>/dev/null || true
    fi
    if command -v nft >/dev/null 2>&1; then
        nft list ruleset > "${BACKUP_DIR}/nftables.bak" 2>/dev/null || true
    fi
    if command -v iptables-save >/dev/null 2>&1; then
        iptables-save > "${BACKUP_DIR}/iptables.bak" 2>/dev/null || true
    fi

    ln -sfn "$BACKUP_DIR" "$LATEST_BACKUP_LINK"
    if [ ! -e "$INITIAL_BACKUP_LINK" ]; then
        ln -sfn "$BACKUP_DIR" "$INITIAL_BACKUP_LINK"
    fi
    log_msg "INFO" "Backup salvo em ${BACKUP_DIR}"
}

tailscale_is_running() {
    command -v tailscale >/dev/null 2>&1 || return 1
    tailscale status --json 2>/dev/null | grep -q '"BackendState":[[:space:]]*"Running"'
}

extract_tailscale_tags() {
    local json
    json="$(tailscale status --json 2>/dev/null || true)"
    if [ -z "$json" ]; then
        printf 'nenhuma'
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 -c '
import json, sys
try:
    data = json.loads(sys.stdin.read())
    tags = (data.get("Self") or {}).get("Tags") or []
    print(", ".join(tags) if tags else "nenhuma")
except Exception:
    print("nenhuma")
' <<< "$json"
        return
    fi
    local self_block tags
    self_block="$(printf '%s' "$json" | tr -d '\n\r ' | sed -n 's/.*"Self":{\(.*\)"Peer":.*/\1/p')"
    tags="$(printf '%s' "${self_block:-}" | grep -o '"Tags":\[[^]]*\]' | head -n1 | sed 's/"Tags":\[//; s/\]//; s/"//g; s/,/, /g' || true)"
    printf '%s' "${tags:-nenhuma}"
}

wait_for_tailscaled() {
    local i=0
    while [ "$i" -lt 20 ]; do
        if systemctl is-active --quiet tailscaled 2>/dev/null; then
            return 0
        fi
        sleep 1
        i=$((i + 1))
    done
    return 1
}

configure_firewall() {
    FIREWALL_STATUS="NAO_APLICADO"
    local engine="none"

    if command -v ufw >/dev/null 2>&1 && LC_ALL=C ufw status 2>/dev/null | grep -qi '^Status:[[:space:]]*active'; then
        engine="ufw"
        step "Configurando firewall UFW (interface tailscale0, porta TCP 22)..."
        LC_ALL=C ufw allow in on tailscale0 from "$TAILNET_CIDR" to any port 22 proto tcp comment "$FIREWALL_COMMENT" >/dev/null
        if LC_ALL=C ufw status 2>/dev/null | grep -q "tailscale0"; then
            FIREWALL_STATUS="OK (UFW / tailscale0)"
        else
            fail 60 "Nao foi possivel validar a regra SSH na interface tailscale0 no UFW."
        fi
    elif command -v firewall-cmd >/dev/null 2>&1 && [ "$(firewall-cmd --state 2>/dev/null || true)" = "running" ]; then
        engine="firewalld"
        step "Configurando firewalld (zona dedicada na interface tailscale0, porta TCP 22)..."
        local rich_rule="rule family=\"ipv4\" source address=\"${TAILNET_CIDR}\" port protocol=\"tcp\" port=\"22\" accept"
        local zone=""
        if ! zone="$(firewall-cmd --get-zone-of-interface=tailscale0 2>/dev/null)" || [ -z "$zone" ] || [ "$zone" = "no zone" ]; then
            zone="darckware-tailscale"
            if ! firewall-cmd --permanent --get-zones 2>/dev/null | tr ' ' '\n' | grep -qx "$zone"; then
                firewall-cmd --permanent --new-zone="$zone" >/dev/null 2>&1 || true
            fi
            firewall-cmd --permanent --zone="$zone" --add-interface=tailscale0 >/dev/null 2>&1 || true
            firewall-cmd --reload >/dev/null 2>&1 || true
            if ! firewall-cmd --get-zones 2>/dev/null | tr ' ' '\n' | grep -qx "$zone"; then
                zone="$(firewall-cmd --get-default-zone 2>/dev/null || echo public)"
                firewall-cmd --permanent --zone="$zone" --add-interface=tailscale0 >/dev/null 2>&1 || true
            fi
        fi
        firewall-cmd --permanent --zone="$zone" --add-rich-rule="$rich_rule" >/dev/null
        firewall-cmd --reload >/dev/null
        if firewall-cmd --zone="$zone" --query-rich-rule="$rich_rule" >/dev/null 2>&1; then
            FIREWALL_STATUS="OK (firewalld / zona $zone)"
        else
            fail 60 "Nao foi possivel validar a regra SSH no firewalld."
        fi
    elif command -v nft >/dev/null 2>&1 && { systemctl is-active --quiet nftables 2>/dev/null || [ -n "$(nft list tables 2>/dev/null | grep -Ev '^table [^ ]+ (ts-|darckware_remote_support)' || true)" ]; }; then
        engine="nftables"
        local ruleset
        ruleset="$(nft list ruleset 2>/dev/null || true)"
        if printf '%s\n' "$ruleset" | grep -qE 'hook input.*policy drop'; then
            step "Configurando nftables (inserindo regra na cadeia input com policy drop)..."
            local target_spec
            target_spec="$(printf '%s\n' "$ruleset" | awk '
                /^table / { tbl=$2 " " $3 }
                /^[[:space:]]*chain / { ch=$2 }
                /hook input/ && /policy drop/ && tbl !~ /ts-/ { print tbl " " ch; exit }
            ')"
            if [ -n "$target_spec" ]; then
                # shellcheck disable=SC2086
                if ! nft list chain $target_spec 2>/dev/null | grep -q "$FIREWALL_COMMENT"; then
                    # shellcheck disable=SC2086
                    nft insert rule $target_spec iifname "tailscale0" ip saddr "$TAILNET_CIDR" tcp dport 22 accept comment "\"${FIREWALL_COMMENT}\""
                fi
                # shellcheck disable=SC2086
                if nft list chain $target_spec 2>/dev/null | grep -q "$FIREWALL_COMMENT"; then
                    FIREWALL_STATUS="OK (nftables / $target_spec — validar persistencia em /etc/nftables.conf)"
                    warn "Regra nftables aplicada em runtime em '$target_spec'; confirme persistencia em /etc/nftables.conf para sobreviver a reinicializacao."
                else
                    fail 60 "Nao foi possivel validar a regra SSH na cadeia nftables '$target_spec'."
                fi
            else
                fail 60 "Cadeia nftables com policy drop detectada, mas nao foi possivel identifica-la automaticamente."
            fi
        else
            step "Configurando nftables (tabela dedicada darckware_remote_support)..."
            nft delete table inet darckware_remote_support >/dev/null 2>&1 || true
            nft -f - <<EOF
table inet darckware_remote_support {
    chain input {
        type filter hook input priority 0; policy accept;
        iifname "tailscale0" ip saddr ${TAILNET_CIDR} tcp dport 22 accept comment "${FIREWALL_COMMENT}"
    }
}
EOF
            if nft list table inet darckware_remote_support 2>/dev/null | grep -q 'tailscale0'; then
                FIREWALL_STATUS="OK (nftables / tailscale0)"
            else
                fail 60 "Nao foi possivel validar a regra SSH no nftables."
            fi
        fi
    elif command -v iptables >/dev/null 2>&1 && iptables -L INPUT -n >/dev/null 2>&1; then
        local ipt_rules
        ipt_rules="$(iptables -S INPUT 2>/dev/null || true)"
        if printf '%s\n' "$ipt_rules" | grep -qE '^-P INPUT (DROP|REJECT)|^-A INPUT .*(DROP|REJECT)'; then
            engine="iptables"
            step "Configurando iptables (interface tailscale0, porta TCP 22)..."
            if ! iptables -C INPUT -i tailscale0 -s "$TAILNET_CIDR" -p tcp --dport 22 -m comment --comment "$FIREWALL_COMMENT" -j ACCEPT 2>/dev/null; then
                iptables -I INPUT 1 -i tailscale0 -s "$TAILNET_CIDR" -p tcp --dport 22 -m comment --comment "$FIREWALL_COMMENT" -j ACCEPT
            fi
            if iptables -C INPUT -i tailscale0 -s "$TAILNET_CIDR" -p tcp --dport 22 -m comment --comment "$FIREWALL_COMMENT" -j ACCEPT 2>/dev/null; then
                if command -v netfilter-persistent >/dev/null 2>&1; then
                    netfilter-persistent save >/dev/null 2>&1 || warn "Nao foi possivel persistir regras iptables via netfilter-persistent."
                    FIREWALL_STATUS="OK (iptables / tailscale0)"
                else
                    FIREWALL_STATUS="OK (iptables / tailscale0 — persistir regras para reinicializacao)"
                    warn "netfilter-persistent ausente; salve as regras iptables para persistir apos reinicializacao."
                fi
            else
                fail 60 "Nao foi possivel validar a regra SSH no iptables."
            fi
        else
            engine="none"
            FIREWALL_STATUS="Sem firewall ativo (protegido por ACL Tailscale; nenhuma regra bloqueante detectada)"
            warn "Nenhum firewall local bloqueante ativo detectado. Nao foi ativado firewall automaticamente para preservar acessos administrativos existentes."
        fi
    else
        engine="none"
        FIREWALL_STATUS="Sem firewall ativo (protegido por ACL Tailscale)"
        warn "Nenhum gerenciador de firewall ativo detectado."
    fi

    sed -i "s/^FIREWALL_ENGINE=.*/FIREWALL_ENGINE=${engine}/" "${BACKUP_DIR}/metadata.env" 2>/dev/null || true
}

check_port_22_listening() {
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | grep -Eq '[:.]22[[:space:]]'
        return $?
    elif command -v netstat >/dev/null 2>&1; then
        netstat -ltn 2>/dev/null | grep -Eq '[:.]22[[:space:]]'
        return $?
    fi
    return 1
}

# ==============================================================================
# Main execution flow
# ==============================================================================
HOSTNAME_VAL="$(hostname 2>/dev/null || echo unknown)"
detect_os

printf '\n'
printf '================================================\n'
printf '          DARCKWARE - REMOTE SUPPORT\n'
printf '                Installer v%s\n' "$INSTALLER_VERSION"
printf '================================================\n'
printf '\n'
printf 'Sistema operacional: LINUX (%s)\n' "$OS_PRETTY"
printf 'Hostname: %s\n' "$HOSTNAME_VAL"
printf '\n'

# 1) Verificar root
if [ "$(id -u)" -ne 0 ]; then
    fail 10 "Privilegios de root obrigatorios. Execute com sudo: sudo bash $0"
fi

init_dirs
log_msg "INFO" "Iniciando ForgeHub Remote Support Installer v${INSTALLER_VERSION} em ${HOSTNAME_VAL} (${OS_PRETTY}, arch=$(uname -m), pkg=${PKG_MANAGER})"

# 2) Verificar estado pre-existente (idempotencia)
TS_ALREADY_RUNNING=0
if tailscale_is_running; then
    TS_ALREADY_RUNNING=1
fi
USER_ALREADY_EXISTS=0
if id "$TARGET_USER" >/dev/null 2>&1; then
    USER_ALREADY_EXISTS=1
fi

# 3) Captura hibrida de credenciais
if [ "$TS_ALREADY_RUNNING" -eq 0 ]; then
    if [ -n "${TAILSCALE_AUTHKEY:-}" ]; then
        AUTH_KEY="$TAILSCALE_AUTHKEY"
        printf 'Auth Key do Tailscale: **************** (fornecida)\n'
    else
        printf 'Auth Key do Tailscale: '
        read -r -s AUTH_KEY
        printf '\n'
    fi
    if ! validate_auth_key "$AUTH_KEY"; then
        fail 20 "Auth Key do Tailscale invalida. Esperado formato tskey-..."
    fi
else
    step "Tailscale ja esta autenticado e conectado; preservando sessao atual."
fi

if [ "$USER_ALREADY_EXISTS" -eq 0 ]; then
    if [ -n "${DARCKWARE_PASSWORD:-}" ]; then
        USER_PASSWORD="$DARCKWARE_PASSWORD"
        printf 'Senha do usuario darckware: **************** (fornecida)\n'
    else
        printf 'Senha do usuario darckware: '
        read -r -s USER_PASSWORD
        printf '\n'
    fi
    if ! validate_password_complexity "$USER_PASSWORD"; then
        fail 20 "Senha do usuario darckware nao atende a politica (minimo 12 caracteres, maiuscula, minuscula, numero e simbolo)."
    fi
else
    step "Usuario '${TARGET_USER}' ja existe; as credenciais existentes serao preservadas."
fi

printf '\nIniciando instalacao automatica...\n\n'

# 4) Backup previo
save_backup

# 5) Tailscale
STATUS_TAILSCALE="FALHA"
STATUS_AUTH="FALHA"
TAILSCALE_IP="N/A"
TAILSCALE_TAGS="nenhuma"

if ! command -v tailscale >/dev/null 2>&1; then
    step "Instalando Tailscale a partir do repositorio oficial..."
    TS_SCRIPT="$(mktemp /tmp/darckware-ts-install.XXXXXX.sh)"
    chmod 600 "$TS_SCRIPT"
    TMP_FILES+=("$TS_SCRIPT")
    download_to_file "https://tailscale.com/install.sh" "$TS_SCRIPT" || fail 30 "Falha ao baixar instalador oficial do Tailscale."
    sh "$TS_SCRIPT" || fail 30 "Instalacao do Tailscale falhou."
else
    step "Tailscale ja instalado."
fi

command -v tailscale >/dev/null 2>&1 || fail 30 "Binario tailscale nao encontrado apos a instalacao."

step "Habilitando e iniciando servico tailscaled..."
systemctl enable --now tailscaled >/dev/null 2>&1 || fail 30 "Falha ao habilitar/iniciar tailscaled."
wait_for_tailscaled || fail 30 "Servico tailscaled nao ficou ativo dentro do tempo limite."
STATUS_TAILSCALE="OK"

if [ "$TS_ALREADY_RUNNING" -eq 0 ]; then
    step "Autenticando na Tailnet..."
    TS_KEY_FILE="$(mktemp "${RS_BACKUP_DIR}/ts-auth.XXXXXX")"
    chmod 600 "$TS_KEY_FILE"
    TMP_FILES+=("$TS_KEY_FILE")
    printf '%s' "$AUTH_KEY" > "$TS_KEY_FILE"
    if ! tailscale up --auth-key="file:${TS_KEY_FILE}" >/dev/null 2>&1; then
        rm -f "$TS_KEY_FILE" 2>/dev/null || true
        fail 30 "Falha ao autenticar o Tailscale com a Auth Key informada."
    fi
    rm -f "$TS_KEY_FILE" 2>/dev/null || true
fi

tailscale_is_running || fail 30 "Tailscale nao confirmou estado Running."
TAILSCALE_IP="$(tailscale ip -4 2>/dev/null | head -n1 | tr -d '[:space:]')"
if ! is_tailnet_ipv4 "$TAILSCALE_IP"; then
    fail 30 "Nao foi possivel identificar um endereco IPv4 valido da Tailnet."
fi
TAILSCALE_TAGS="$(extract_tailscale_tags)"
STATUS_AUTH="OK"
step "Tailscale conectado: ${TAILSCALE_IP} (tags: ${TAILSCALE_TAGS})"

# 6) OpenSSH Server e Client
STATUS_SSH_SERVER="FALHA"
STATUS_SSH_CLIENT="FALHA"
STATUS_PORT_22="FALHA"
SSH_SERVICE=""

step "Verificando e instalando OpenSSH Server e Client..."
if ! command -v sshd >/dev/null 2>&1 && [ ! -x /usr/sbin/sshd ]; then
    if [ "$OS_FAMILY" = "debian" ]; then
        pkg_install openssh-server openssh-client || fail 40 "Falha ao instalar openssh-server/openssh-client."
    else
        pkg_install openssh-server openssh-clients || fail 40 "Falha ao instalar openssh-server/openssh-clients."
    fi
elif ! command -v ssh >/dev/null 2>&1; then
    if [ "$OS_FAMILY" = "debian" ]; then
        pkg_install openssh-client || fail 40 "Falha ao instalar openssh-client."
    else
        pkg_install openssh-clients || fail 40 "Falha ao instalar openssh-clients."
    fi
fi

if systemctl list-unit-files 2>/dev/null | grep -q '^ssh\.service'; then
    SSH_SERVICE="ssh"
elif systemctl list-unit-files 2>/dev/null | grep -q '^sshd\.service'; then
    SSH_SERVICE="sshd"
else
    SSH_SERVICE="sshd"
fi

systemctl enable --now "$SSH_SERVICE" >/dev/null 2>&1 || systemctl enable --now ssh >/dev/null 2>&1 || systemctl enable --now sshd >/dev/null 2>&1 || fail 40 "Falha ao iniciar servico OpenSSH ($SSH_SERVICE)."
if ! systemctl is-active --quiet "$SSH_SERVICE" 2>/dev/null; then
    if systemctl is-active --quiet ssh 2>/dev/null; then
        SSH_SERVICE="ssh"
    elif systemctl is-active --quiet sshd 2>/dev/null; then
        SSH_SERVICE="sshd"
    else
        fail 40 "Servico OpenSSH ($SSH_SERVICE) nao esta ativo."
    fi
fi
STATUS_SSH_SERVER="OK"
if command -v ssh >/dev/null 2>&1; then
    STATUS_SSH_CLIENT="OK"
fi

PORT_OK=0
for _ in 1 2 3 4 5; do
    if check_port_22_listening; then
        PORT_OK=1
        break
    fi
    sleep 1
done
[ "$PORT_OK" -eq 1 ] || fail 40 "Porta TCP 22 nao esta em escuta."
STATUS_PORT_22="OK"

# 7) Usuario administrativo darckware (sem UID 0, sem NOPASSWD, preservando senha se existir)
STATUS_USER="FALHA"
STATUS_PRIVILEGES="FALHA"
USER_NOTE=""

step "Configurando usuario administrativo '${TARGET_USER}' (grupo ${ADMIN_GROUP}, sem NOPASSWD)..."
if [ "$USER_ALREADY_EXISTS" -eq 0 ]; then
    useradd -m -d "$TARGET_HOME" -s "$TARGET_SHELL" -c "$TARGET_GECOS" "$TARGET_USER" || fail 50 "Falha ao criar usuario ${TARGET_USER}."
    printf '%s:%s\n' "$TARGET_USER" "$USER_PASSWORD" | chpasswd || fail 50 "Falha ao definir senha do usuario ${TARGET_USER}."
    USER_NOTE="criado"
else
    usermod -s "$TARGET_SHELL" "$TARGET_USER" 2>/dev/null || true
    USER_NOTE="ja existia (senha preservada)"
fi

USER_UID="$(id -u "$TARGET_USER" 2>/dev/null || echo '')"
if [ -z "$USER_UID" ] || [ "$USER_UID" -eq 0 ]; then
    fail 50 "UID invalido para '${TARGET_USER}' (UID 0 nao permitido)."
fi

getent group "$ADMIN_GROUP" >/dev/null 2>&1 || fail 50 "Grupo administrativo '${ADMIN_GROUP}' nao encontrado."
if ! id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx "$ADMIN_GROUP"; then
    usermod -aG "$ADMIN_GROUP" "$TARGET_USER" || fail 50 "Falha ao adicionar '${TARGET_USER}' ao grupo '${ADMIN_GROUP}'."
fi
id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx "$ADMIN_GROUP" || fail 50 "Validacao de associacao ao grupo '${ADMIN_GROUP}' falhou."

# Ensure sudo binary exists so sudo -i works
if ! command -v sudo >/dev/null 2>&1; then
    step "Instalando pacote sudo..."
    pkg_install sudo || fail 50 "Falha ao instalar sudo."
fi

STATUS_USER="OK (${USER_NOTE})"
STATUS_PRIVILEGES="sudo/root"

# 8) Shell padrao
CURRENT_SHELL="$(getent passwd "$TARGET_USER" | cut -d: -f7)"
if [ "$CURRENT_SHELL" != "$TARGET_SHELL" ]; then
    fail 70 "Shell padrao de '${TARGET_USER}' nao e ${TARGET_SHELL} (atual: ${CURRENT_SHELL})."
fi
STATUS_SHELL="Bash"

# 9) Firewall Linux
configure_firewall

# 10) Inicializacao automatica
STATUS_AUTOSTART="FALHA"
if systemctl is-enabled --quiet tailscaled 2>/dev/null && systemctl is-enabled --quiet "$SSH_SERVICE" 2>/dev/null; then
    STATUS_AUTOSTART="OK"
else
    fail 70 "Validacao de inicializacao automatica falhou (tailscaled / ${SSH_SERVICE})."
fi

# 11) Relatorio final padronizado
printf '\n'
printf '================================================\n'
printf '          DARCKWARE - REMOTE SUPPORT\n'
printf '================================================\n'
printf '\n'
printf 'Sistema operacional.....: %s\n' "$OS_PRETTY"
printf 'Hostname................: %s\n' "$HOSTNAME_VAL"
printf 'Tailscale...............: %s\n' "$STATUS_TAILSCALE"
printf 'Autenticacao............: %s\n' "$STATUS_AUTH"
printf 'IP Tailscale............: %s\n' "$TAILSCALE_IP"
printf 'Tags....................: %s\n' "$TAILSCALE_TAGS"
printf 'OpenSSH Server..........: %s\n' "$STATUS_SSH_SERVER"
printf 'OpenSSH Client..........: %s\n' "$STATUS_SSH_CLIENT"
printf 'Porta TCP 22............: %s\n' "$STATUS_PORT_22"
printf 'Firewall................: %s\n' "$FIREWALL_STATUS"
printf 'Usuario darckware.......: %s\n' "$STATUS_USER"
printf 'Privilegios.............: %s\n' "$STATUS_PRIVILEGES"
printf 'Shell padrao............: %s\n' "$STATUS_SHELL"
printf 'Inicializacao automatica: %s\n' "$STATUS_AUTOSTART"
printf 'Validacao local.........: OK\n'
printf 'Validacao remota........: PENDENTE (testar a partir de dispositivo autorizado na Tailnet)\n'
printf '\n'
printf 'RESULTADO: INSTALACAO CONCLUIDA\n'
printf '\n'
printf 'Acesso remoto:\n'
printf '\n'
printf 'ssh %s@%s\n' "$TARGET_USER" "$TAILSCALE_IP"
printf '\n'
printf 'Log (sem credenciais): %s\n' "$LOG_FILE"
printf 'Backup para rollback : %s\n' "$BACKUP_DIR"
printf '================================================\n'

log_msg "INFO" "Instalacao concluida com sucesso. IP Tailscale: ${TAILSCALE_IP}"
exit 0

#!/usr/bin/env bash
# ==============================================================================
# DARCKWARE - REMOTE SUPPORT ROLLBACK (Linux) v1.0.0
# Safely reverts firewall rules added by install-linux.sh.
# Optional flags: --remove-user (only if created by installer), --logout-tailscale
# ==============================================================================

if [ -z "${BASH_VERSION:-}" ]; then
    if [ -f "$0" ] && command -v bash >/dev/null 2>&1; then
        exec bash "$0" "$@"
    fi
    echo "[ERRO] Execute com bash: sudo bash <arquivo>" >&2
    exit 15
fi

set -euo pipefail
export PATH="${PATH:-}:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

TARGET_USER="darckware"
TAILNET_CIDR="100.64.0.0/10"
FIREWALL_COMMENT="Darckware-SSH-Tailscale"
RS_BACKUP_DIR="${RS_BACKUP_DIR:-/var/backups/darckware-remote-support}"
INITIAL_BACKUP_LINK="${RS_BACKUP_DIR}/initial"
LATEST_BACKUP_LINK="${RS_BACKUP_DIR}/latest"

REMOVE_USER=0
LOGOUT_TAILSCALE=0

for arg in "$@"; do
    case "$arg" in
        --remove-user) REMOVE_USER=1 ;;
        --logout-tailscale) LOGOUT_TAILSCALE=1 ;;
        -h|--help)
            echo "Uso: sudo bash $0 [--remove-user] [--logout-tailscale]"
            exit 0
            ;;
        *)
            echo "[ERRO] Opcao desconhecida: $arg" >&2
            exit 20
            ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "[ERRO] Execute este rollback como root: sudo bash $0" >&2
    exit 10
fi

printf '================================================\n'
printf '     DARCKWARE - REMOTE SUPPORT ROLLBACK\n'
printf '                   v1.0.0\n'
printf '================================================\n'

USER_EXISTED="true"
FIREWALL_ENGINE="auto"
BACKUP_SOURCE=""
if [ -r "${INITIAL_BACKUP_LINK}/metadata.env" ]; then
    BACKUP_SOURCE="$INITIAL_BACKUP_LINK"
elif [ -r "${LATEST_BACKUP_LINK}/metadata.env" ]; then
    BACKUP_SOURCE="$LATEST_BACKUP_LINK"
fi
if [ -n "$BACKUP_SOURCE" ]; then
    # Parse only expected key=value lines safely (never source untrusted shell)
    USER_EXISTED="$({ grep -E '^USER_EXISTED=' "${BACKUP_SOURCE}/metadata.env" || true; } | head -n1 | cut -d= -f2)"
    [ -n "$USER_EXISTED" ] || USER_EXISTED="true"
    FIREWALL_ENGINE="$({ grep -E '^FIREWALL_ENGINE=' "${LATEST_BACKUP_LINK}/metadata.env" 2>/dev/null || grep -E '^FIREWALL_ENGINE=' "${BACKUP_SOURCE}/metadata.env" || true; } | head -n1 | cut -d= -f2)"
    [ -n "$FIREWALL_ENGINE" ] || FIREWALL_ENGINE="auto"
    printf '[*] Backup carregado de %s (firewall=%s, user_existed=%s)\n' "$BACKUP_SOURCE" "$FIREWALL_ENGINE" "$USER_EXISTED"
else
    printf '[!] Nenhum backup encontrado em %s; revertendo regras conhecidas.\n' "$LATEST_BACKUP_LINK"
fi

# 1) Remover regras de firewall criadas pelo instalador
if [ "$FIREWALL_ENGINE" = "ufw" ] || { [ "$FIREWALL_ENGINE" = "auto" ] && command -v ufw >/dev/null 2>&1; }; then
    if command -v ufw >/dev/null 2>&1; then
        LC_ALL=C ufw delete allow in on tailscale0 from "$TAILNET_CIDR" to any port 22 proto tcp >/dev/null 2>&1 || true
        printf '[*] Regra UFW (tailscale0 TCP 22) removida.\n'
    fi
fi

if [ "$FIREWALL_ENGINE" = "firewalld" ] || { [ "$FIREWALL_ENGINE" = "auto" ] && command -v firewall-cmd >/dev/null 2>&1; }; then
    if command -v firewall-cmd >/dev/null 2>&1 && [ "$(firewall-cmd --state 2>/dev/null || true)" = "running" ]; then
        rich_rule="rule family=\"ipv4\" source address=\"${TAILNET_CIDR}\" port protocol=\"tcp\" port=\"22\" accept"
        zone=""
        if ! zone="$(firewall-cmd --get-zone-of-interface=tailscale0 2>/dev/null)" || [ -z "$zone" ] || [ "$zone" = "no zone" ]; then
            zone="$(firewall-cmd --get-default-zone 2>/dev/null || echo public)"
        fi
        firewall-cmd --permanent --zone="$zone" --remove-rich-rule="$rich_rule" >/dev/null 2>&1 || true
        firewall-cmd --permanent --zone="darckware-tailscale" --remove-rich-rule="$rich_rule" >/dev/null 2>&1 || true
        firewall-cmd --reload >/dev/null 2>&1 || true
        printf '[*] Regra firewalld removida da zona %s.\n' "$zone"
    fi
fi

if [ "$FIREWALL_ENGINE" = "nftables" ] || { [ "$FIREWALL_ENGINE" = "auto" ] && command -v nft >/dev/null 2>&1; }; then
    if command -v nft >/dev/null 2>&1; then
        nft delete table inet darckware_remote_support >/dev/null 2>&1 || true
        printf '[*] Tabela nftables darckware_remote_support removida.\n'
    fi
fi

if [ "$FIREWALL_ENGINE" = "iptables" ] || { [ "$FIREWALL_ENGINE" = "auto" ] && command -v iptables >/dev/null 2>&1; }; then
    if command -v iptables >/dev/null 2>&1; then
        while iptables -C INPUT -i tailscale0 -s "$TAILNET_CIDR" -p tcp --dport 22 -m comment --comment "$FIREWALL_COMMENT" -j ACCEPT 2>/dev/null; do
            iptables -D INPUT -i tailscale0 -s "$TAILNET_CIDR" -p tcp --dport 22 -m comment --comment "$FIREWALL_COMMENT" -j ACCEPT || break
        done
        printf '[*] Regra iptables (%s) removida.\n' "$FIREWALL_COMMENT"
    fi
fi

# 2) Remocao opcional do usuario darckware
if [ "$REMOVE_USER" -eq 1 ]; then
    if [ "$USER_EXISTED" = "true" ]; then
        printf '[!] Usuario %s ja existia antes do instalador (ou sem backup); preservado por seguranca.\n' "$TARGET_USER"
    elif id "$TARGET_USER" >/dev/null 2>&1; then
        userdel -r "$TARGET_USER" 2>/dev/null || userdel "$TARGET_USER"
        printf '[*] Usuario %s removido.\n' "$TARGET_USER"
    fi
else
    printf '[*] Usuario %s preservado (use --remove-user para remover se foi criado pelo instalador).\n' "$TARGET_USER"
fi

# 3) Desconexao opcional do Tailscale
if [ "$LOGOUT_TAILSCALE" -eq 1 ]; then
    if command -v tailscale >/dev/null 2>&1; then
        tailscale logout || true
        printf '[*] Tailscale desconectado (logout).\n'
    fi
else
    printf '[*] Tailscale preservado (use --logout-tailscale para desconectar).\n'
fi

printf '================================================\n'
printf 'ROLLBACK CONCLUIDO\n'
printf '================================================\n'
exit 0

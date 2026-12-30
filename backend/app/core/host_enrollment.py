"""Enrollment scripts: one run on a new station (through RustDesk, as
administrator) leaves it fully in remote support (2026-10-16, Marcelo:
"preciso ter o tailscale instalado e openssh"):

1. Tailscale installed and joined with the client's tag (single-use auth key,
   core/tailscale_api.py), named exactly as the inventory row so ForgeHub
   links the device by name the moment it appears.
2. SSH server on, reachable from the tailnet only (Windows: PowerShell as the
   default shell).
3. Local account `darckware` (administrator; Linux: passwordless sudo, since
   commands run non-interactively) with a strong password generated for this
   station and stored encrypted on its row, and ForgeHub's key authorized.

Idempotent: a station already in the tailnet keeps its connection (only its
name is set), an existing account gets the new password. Values embedded in
the scripts are validated or generated from a quote-free alphabet, so nothing
becomes script syntax. No backslash escapes in these templates other than the
doubled ones -- a "\\v" once became a vertical tab and broke sshd on a station.
"""
import re
import secrets
import string

from app.core.host_preparation import TAILNET_CIDR, _posix_key_block

LOGIN = "darckware"
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_TAG_RE = re.compile(r"^tag:[a-z0-9][a-z0-9-]{0,62}$")
_AUTHKEY_RE = re.compile(r"^tskey-[A-Za-z0-9-]+$")
_PUBKEY_RE = re.compile(r"^ssh-(?:ed25519|rsa) [A-Za-z0-9+/=]+(?: [\w.@:-]+)?$")
# No quotes, backticks, $ or backslash: safe inside '...' in PowerShell and sh.
_PASSWORD_ALPHABET = string.ascii_letters + string.digits + "!#%*+-=?@_"


class EnrollmentError(ValueError):
    pass


def generate_password(length: int = 20) -> str:
    """Strong, with at least one of each class (Windows complexity rules)."""
    while True:
        pw = "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))
        if (
            any(c.islower() for c in pw)
            and any(c.isupper() for c in pw)
            and any(c.isdigit() for c in pw)
            and any(c in "!#%*+-=?@_" for c in pw)
        ):
            return pw


def validate_station_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not _NAME_RE.match(name):
        raise EnrollmentError(
            "Use a station name with lowercase letters, digits and hyphens (e.g. gat-adm-pc02)"
        )
    return name


def _check(name: str, tag: str, auth_key: str, password: str, public_key: str) -> None:
    if not _NAME_RE.match(name):
        raise EnrollmentError("Invalid station name")
    if not _TAG_RE.match(tag):
        raise EnrollmentError("Invalid tag (expected tag:<name>)")
    if not _AUTHKEY_RE.match(auth_key):
        raise EnrollmentError("Invalid Tailscale auth key")
    if not password or any(c not in _PASSWORD_ALPHABET for c in password):
        raise EnrollmentError("Invalid generated password")
    if not _PUBKEY_RE.match(public_key or ""):
        raise EnrollmentError("Invalid public key")


def windows_script(name: str, tag: str, auth_key: str, password: str, public_key: str) -> str:
    _check(name, tag, auth_key, password, public_key)
    return f"""# ForgeHub - ingresso da estacao '{name}' no suporte remoto
# Rodar UMA vez no PowerShell como administrador. Pode repetir sem problema.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {{
    throw 'Execute no PowerShell aberto como Administrador'
}}

# 1) Tailscale instalado e na rede da Darckware ({tag})
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$ts = "$env:ProgramFiles\\Tailscale\\tailscale.exe"
$secDir = Join-Path $env:ProgramData ('Darckware\\enroll-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $secDir | Out-Null
& icacls $secDir /inheritance:r /grant '*S-1-5-32-544:(OI)(CI)F' /grant '*S-1-5-18:(OI)(CI)F' 2>&1 | Out-Null
try {{
    if (-not (Test-Path -LiteralPath $ts)) {{
        $rawArch = if ($env:PROCESSOR_ARCHITEW6432) {{ $env:PROCESSOR_ARCHITEW6432 }} else {{ $env:PROCESSOR_ARCHITECTURE }}
        $arch = if ($rawArch -eq 'ARM64') {{ 'arm64' }} else {{ 'amd64' }}
        $msi = Join-Path $secDir "tailscale-setup-$arch.msi"
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 120 "https://pkgs.tailscale.com/stable/tailscale-setup-latest-$arch.msi" -OutFile $msi
        $sig = Get-AuthenticodeSignature -FilePath $msi
        if ($sig.Status -ne 'Valid' -or -not ($sig.SignerCertificate.Subject -match '(^|,\\s*)CN=(")?Tailscale Inc\\.?\\2(,|$)')) {{
            throw "Assinatura digital invalida do instalador Tailscale (Status=$($sig.Status))"
        }}
        $p = Start-Process msiexec.exe -Wait -PassThru -ArgumentList "/i `"$msi`" /quiet /norestart TS_UNATTENDEDMODE=always"
        if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) {{ throw "msiexec falhou ao instalar Tailscale (codigo $($p.ExitCode))" }}
        Start-Sleep -Seconds 5
    }}
    Set-Service Tailscale -StartupType Automatic -ErrorAction SilentlyContinue
    if ((Get-Service Tailscale -ErrorAction SilentlyContinue).Status -ne 'Running') {{ Start-Service Tailscale }}
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {{
        $rawSt = (& $ts status --json 2>&1 | ForEach-Object {{ [string]$_ }}) -join "`n"
        $state = if ($LASTEXITCODE -eq 0 -and $rawSt) {{ ($rawSt | ConvertFrom-Json).BackendState }} else {{ $null }}
    }} catch {{ $state = $null }} finally {{ $ErrorActionPreference = $prevEap }}
    if ($state -ne 'Running') {{
        $keyFile = Join-Path $secDir 'auth.key'
        $utf8NoBomKey = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($keyFile, '{auth_key}', $utf8NoBomKey)
        $ErrorActionPreference = 'Continue'
        $tsOut = & $ts up "--auth-key=file:$keyFile" --hostname={name} --unattended 2>&1 | ForEach-Object {{ [string]$_ }}
        $tsCode = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($tsCode -ne 0 -and (($tsOut -join ' ') -match '401 Unauthorized|already in use by')) {{
            $viaTs = ($env:SSH_CONNECTION -match '^100\\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\\.') -or
                (@(Get-NetTCPConnection -State Established -ErrorAction SilentlyContinue | Where-Object {{
                    ($_.LocalPort -eq 22 -or $_.LocalPort -eq 3389) -and
                    ($_.RemoteAddress -match '^100\\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\\.' -or
                     $_.LocalAddress -match '^100\\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\\.')
                }}).Count -gt 0)
            if ($viaTs) {{
                throw 'Conflito 401 da Tailscale detectado durante sessao via Tailscale; execute localmente ou na sessao proprietaria.'
            }}
            Stop-Service Tailscale -Force -ErrorAction SilentlyContinue
            Get-Process -Name 'tailscale-ipn' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
            Set-Service Tailscale -StartupType Automatic
            Start-Service Tailscale
            Start-Sleep -Seconds 5
            & $ts up "--auth-key=file:$keyFile" --hostname={name} --unattended
            if ($LASTEXITCODE -ne 0) {{ throw "tailscale up falhou apos recuperacao 401 ($LASTEXITCODE)" }}
        }} elseif ($tsCode -ne 0) {{
            throw "tailscale up falhou ($tsCode)"
        }}
    }} else {{
        & $ts set --hostname={name}
        if ($LASTEXITCODE -ne 0) {{ throw "tailscale set falhou ($LASTEXITCODE)" }}
    }}
}} finally {{
    Remove-Item -LiteralPath $secDir -Recurse -Force -ErrorAction SilentlyContinue
}}

# 2) Servidor OpenSSH ligado, so pela tailnet, PowerShell como shell padrao
# (so instala se o servico sshd ainda nao existir: ha maquinas com o OpenSSH
#  instalado pelo MSI avulso, onde o recurso do Windows nao aparece e a instalacao e negada)
if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {{
    if ((Get-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0).State -ne 'Installed') {{
        Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0 | Out-Null
    }}
}}
if (-not (Test-Path "$env:SystemRoot\\System32\\OpenSSH\\ssh.exe")) {{
    $clientCap = Get-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0 -ErrorAction SilentlyContinue
    if ($clientCap -and $clientCap.State -ne 'Installed') {{
        Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0 | Out-Null
    }}
}}
Set-Service sshd -StartupType Automatic
Start-Service sshd
New-Item -Path 'HKLM:\\SOFTWARE\\OpenSSH' -Force | Out-Null
New-ItemProperty -Path 'HKLM:\\SOFTWARE\\OpenSSH' -Name DefaultShell `
    -Value "$env:SystemRoot\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -PropertyType String -Force | Out-Null
Disable-NetFirewallRule -Name OpenSSH-Server-In-TCP -ErrorAction SilentlyContinue
$tsAlias = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object {{ $_.InterfaceAlias -like '*Tailscale*' -or $_.IPAddress -match '^100\\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\\.' }} |
    Select-Object -First 1 -ExpandProperty InterfaceAlias)
if (-not (Get-NetFirewallRule -Name sshd-tailnet -ErrorAction SilentlyContinue)) {{
    $fwParams = @{{
        Name = 'sshd-tailnet'
        DisplayName = 'OpenSSH (somente tailnet)'
        Direction = 'Inbound'
        Protocol = 'TCP'
        LocalPort = 22
        RemoteAddress = '{TAILNET_CIDR}'
        Action = 'Allow'
    }}
    if ($tsAlias) {{ $fwParams.InterfaceAlias = $tsAlias }}
    New-NetFirewallRule @fwParams | Out-Null
}}

# 3) Conta {LOGIN} (administradora) com senha unica desta estacao + chave do ForgeHub
$pw = ConvertTo-SecureString '{password}' -AsPlainText -Force
if (Get-LocalUser -Name {LOGIN} -ErrorAction SilentlyContinue) {{
    Set-LocalUser -Name {LOGIN} -Password $pw -PasswordNeverExpires $true -AccountNeverExpires
    Enable-LocalUser -Name {LOGIN}
}} else {{
    New-LocalUser -Name {LOGIN} -Password $pw -PasswordNeverExpires -AccountNeverExpires `
        -Description 'ForgeHub - suporte remoto Darckware' | Out-Null
}}
$adminSid = New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')
$adminGroup = ($adminSid.Translate([System.Security.Principal.NTAccount]).Value -split '\\\\')[-1]
$isAdmin = $false
try {{
    $g = [ADSI]"WinNT://./$adminGroup,group"
    foreach ($m in @($g.Invoke('Members'))) {{
        if ($m.GetType().InvokeMember('Name', 'GetProperty', $null, $m, $null) -ieq '{LOGIN}') {{ $isAdmin = $true; break }}
    }}
}} catch {{
    $isAdmin = ((Get-LocalGroupMember -SID S-1-5-32-544 -ErrorAction SilentlyContinue | Where-Object {{ $_.Name -like '*\\{LOGIN}' }}) -ne $null)
}}
if (-not $isAdmin) {{
    try {{
        Add-LocalGroupMember -SID S-1-5-32-544 -Member {LOGIN} -ErrorAction Stop
    }} catch {{
        net localgroup "$adminGroup" '{LOGIN}' /add | Out-Null
        if ($LASTEXITCODE -ne 0) {{ throw "Falha ao adicionar '{LOGIN}' ao grupo $adminGroup ($LASTEXITCODE)" }}
    }}
}}
$key = '{public_key}'
$sshDir = "$env:ProgramData\\ssh"
New-Item -ItemType Directory -Force -Path $sshDir | Out-Null
$file = "$sshDir\\administrators_authorized_keys"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$existing = if (Test-Path $file) {{ [IO.File]::ReadAllLines($file) }} else {{ @() }}
if ($existing -notcontains $key) {{
    $lines = @($existing | Where-Object {{ $_ -ne '' }}) + @($key)
    [IO.File]::WriteAllLines($file, $lines, $utf8NoBom)
}}
icacls $file /inheritance:r /grant "*S-1-5-32-544:F" /grant "*S-1-5-18:F" | Out-Null
if ($LASTEXITCODE -ne 0) {{ throw "icacls falhou em $file ($LASTEXITCODE)" }}

Write-Host ''
Write-Host "Tailscale: $((& $ts ip -4) -join ' ')"
Get-Service sshd | Select-Object Name, Status, StartType | Format-Table -AutoSize
Write-Host 'Pronto: volte ao ForgeHub, a estacao deve aparecer como Pronta em ate 1 minuto.'
"""


def linux_script(name: str, tag: str, auth_key: str, password: str, public_key: str) -> str:
    _check(name, tag, auth_key, password, public_key)
    return f"""#!/bin/sh
# ForgeHub - ingresso da estacao '{name}' no suporte remoto
# Rodar UMA vez como root: sudo sh ingressar.sh  (pode repetir sem problema)
set -e
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"
if [ "$(id -u)" -ne 0 ]; then echo "Rode como root (ou com sudo)." >&2; exit 1; fi

# 1) Tailscale instalado e na rede da Darckware ({tag})
if ! command -v tailscale >/dev/null 2>&1; then
    if command -v curl >/dev/null 2>&1; then curl -fsSL https://tailscale.com/install.sh | sh
    elif command -v wget >/dev/null 2>&1; then wget -qO- https://tailscale.com/install.sh | sh
    else echo "curl ou wget necessario para instalar a Tailscale" >&2; exit 15
    fi
fi
systemctl enable --now tailscaled >/dev/null 2>&1 || true
if tailscale status --json 2>/dev/null | grep -q '"BackendState": *"Running"'; then
    tailscale set --hostname={name}
else
    ts_key_tmp=$(mktemp /tmp/fh-tskey.XXXXXX)
    chmod 600 "$ts_key_tmp"
    trap 'rm -f "$ts_key_tmp"' EXIT INT TERM
    printf '%s' '{auth_key}' > "$ts_key_tmp"
    tailscale up --auth-key="file:$ts_key_tmp" --hostname={name}
    rm -f "$ts_key_tmp"
fi

# 2) Servidor SSH ligado; firewall liberado pela tailnet
if ! command -v sshd >/dev/null 2>&1 && [ ! -x /usr/sbin/sshd ]; then
    if command -v apt-get >/dev/null 2>&1; then apt-get update -qq && apt-get install -y -qq openssh-server openssh-client
    elif command -v dnf >/dev/null 2>&1; then dnf install -y -q openssh-server openssh-clients
    elif command -v yum >/dev/null 2>&1; then yum install -y -q openssh-server openssh-clients
    elif command -v zypper >/dev/null 2>&1; then zypper -q install -y openssh
    fi
fi
systemctl enable --now ssh 2>/dev/null || systemctl enable --now sshd
if command -v ufw >/dev/null 2>&1 && LC_ALL=C ufw status | grep -qi '^Status:[[:space:]]*active'; then
    LC_ALL=C ufw allow in on tailscale0 from {TAILNET_CIDR} to any port 22 proto tcp
elif command -v firewall-cmd >/dev/null 2>&1 && [ "$(firewall-cmd --state 2>/dev/null || true)" = "running" ]; then
    ZONE=""
    if ! ZONE=$(firewall-cmd --get-zone-of-interface=tailscale0 2>/dev/null) || [ -z "$ZONE" ] || [ "$ZONE" = "no zone" ]; then
        ZONE="darckware-tailscale"
        firewall-cmd --permanent --get-zones 2>/dev/null | tr ' ' '\\n' | grep -qx "$ZONE" || firewall-cmd --permanent --new-zone="$ZONE" >/dev/null 2>&1 || true
        firewall-cmd --permanent --zone="$ZONE" --add-interface=tailscale0 >/dev/null 2>&1 || true
        firewall-cmd --reload >/dev/null 2>&1 || true
        firewall-cmd --get-zones 2>/dev/null | tr ' ' '\\n' | grep -qx "$ZONE" || ZONE=$(firewall-cmd --get-default-zone 2>/dev/null || echo public)
    fi
    firewall-cmd --permanent --zone="$ZONE" --add-rich-rule='rule family="ipv4" source address="{TAILNET_CIDR}" port protocol="tcp" port="22" accept' >/dev/null
    firewall-cmd --reload >/dev/null
elif command -v nft >/dev/null 2>&1 && (systemctl is-active --quiet nftables 2>/dev/null || [ -n "$(nft list tables 2>/dev/null | grep -Ev '^table [^ ]+ (ts-|darckware_remote_support)' || true)" ]); then
    if nft list ruleset 2>/dev/null | grep -qE 'hook input.*policy drop'; then
        NFT_TARGET=$(nft list ruleset 2>/dev/null | awk '/^table /{{t=$2" "$3}} /^[[:space:]]*chain /{{c=$2}} /hook input/ && /policy drop/ && t !~ /ts-/ {{print t" "c; exit}}')
        [ -n "$NFT_TARGET" ] && nft insert rule $NFT_TARGET iifname "tailscale0" ip saddr {TAILNET_CIDR} tcp dport 22 accept
    else
        nft delete table inet darckware_remote_support >/dev/null 2>&1 || true
        printf 'table inet darckware_remote_support {{\\n  chain input {{\\n    type filter hook input priority 0; policy accept;\\n    iifname "tailscale0" ip saddr {TAILNET_CIDR} tcp dport 22 accept\\n  }}\\n}}\\n' | nft -f -
    fi
elif command -v iptables >/dev/null 2>&1 && iptables -S INPUT 2>/dev/null | grep -qE 'DROP|REJECT'; then
    iptables -C INPUT -i tailscale0 -s {TAILNET_CIDR} -p tcp --dport 22 -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -i tailscale0 -s {TAILNET_CIDR} -p tcp --dport 22 -j ACCEPT
fi

# 3) Conta {LOGIN} com senha unica desta estacao, sudo sem senha (comandos
#    do ForgeHub rodam sem terminal) e chave do ForgeHub
id '{LOGIN}' >/dev/null 2>&1 || useradd -m -s /bin/bash '{LOGIN}'
usermod -U -s /bin/bash '{LOGIN}' 2>/dev/null || true
command -v chage >/dev/null 2>&1 && chage -E -1 -M -1 '{LOGIN}' 2>/dev/null || true
echo '{LOGIN}:{password}' | chpasswd
mkdir -p /etc/sudoers.d
sudo_tmp=$(mktemp /tmp/fh-sudoers.XXXXXX)
printf '%s ALL=(ALL) NOPASSWD:ALL\\n' '{LOGIN}' > "$sudo_tmp"
chmod 440 "$sudo_tmp"
if command -v visudo >/dev/null 2>&1; then
    visudo -cf "$sudo_tmp" >/dev/null
fi
mv -f "$sudo_tmp" '/etc/sudoers.d/{LOGIN}'
chmod 440 '/etc/sudoers.d/{LOGIN}'
if command -v ucr >/dev/null 2>&1 && [ "$(ucr get auth/sshd/restrict 2>/dev/null)" = "yes" ]; then
    ucr set 'auth/sshd/user/{LOGIN}=yes'
fi

{_posix_key_block(LOGIN, public_key)}
echo "Tailscale: $(tailscale ip -4)"
echo 'Pronto: volte ao ForgeHub, a estacao deve aparecer como Pronta em ate 1 minuto.'
"""


def enrollment_script(os_family: str, **kwargs: str) -> tuple[str, str]:
    if os_family == "windows":
        return windows_script(**kwargs), "powershell"
    if os_family == "linux":
        return linux_script(**kwargs), "sh"
    raise EnrollmentError("Enrollment is available for Windows and Linux stations for now")

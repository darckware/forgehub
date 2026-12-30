# ==============================================================================
# DARCKWARE - REMOTE SUPPORT ROLLBACK (Windows) v1.0.0
# Reverts firewall and OpenSSH DefaultShell changes from latest backup snapshot.
# Optional flags: -RemoveUser (only if created by installer), -LogoutTailscale
# ==============================================================================
param(
    [switch]$RemoveUser,
    [switch]$LogoutTailscale
)

$ErrorActionPreference = 'Stop'

$TARGET_USER = 'darckware'
$FIREWALL_RULE_NAME = 'Darckware-SSH-Tailscale'
$STATE_DIR = Join-Path $env:ProgramData 'Darckware\RemoteSupport'
$INITIAL_BACKUP_FILE = Join-Path $STATE_DIR 'initial-backup.json'
$LATEST_BACKUP_FILE = Join-Path $STATE_DIR 'latest-backup.json'

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host '[ERRO] Execute este rollback no PowerShell como Administrador.' -ForegroundColor Red
    exit 10
}

Write-Host '================================================'
Write-Host '     DARCKWARE - REMOTE SUPPORT ROLLBACK'
Write-Host '                   v1.0.0'
Write-Host '================================================'

$backup = $null
if (Test-Path -LiteralPath $INITIAL_BACKUP_FILE) {
    $backup = Get-Content -LiteralPath $INITIAL_BACKUP_FILE -Raw | ConvertFrom-Json
    Write-Host "[*] Backup inicial encontrado: $($backup.timestamp)"
} elseif (Test-Path -LiteralPath $LATEST_BACKUP_FILE) {
    $backup = Get-Content -LiteralPath $LATEST_BACKUP_FILE -Raw | ConvertFrom-Json
    Write-Host "[*] Backup encontrado: $($backup.timestamp)"
} else {
    Write-Host '[!] Nenhum backup encontrado; aplicando reversao segura padrao.' -ForegroundColor Yellow
}

# 1) Remover regra de firewall Darckware-SSH-Tailscale
$rule = Get-NetFirewallRule -Name $FIREWALL_RULE_NAME -ErrorAction SilentlyContinue
if ($rule) {
    Remove-NetFirewallRule -Name $FIREWALL_RULE_NAME -ErrorAction Stop
    Write-Host "[*] Regra de firewall '$FIREWALL_RULE_NAME' removida."
} else {
    Write-Host "[*] Regra de firewall '$FIREWALL_RULE_NAME' nao existia."
}

# 2) Restaurar regra OpenSSH-Server-In-TCP se estava habilitada antes
if ($backup -and $backup.openssh_firewall_rule_existed -and $backup.openssh_firewall_rule_enabled) {
    if (Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue) {
        Enable-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
        Write-Host '[*] Regra OpenSSH-Server-In-TCP restaurada (habilitada).'
    }
}

# 3) Restaurar DefaultShell do OpenSSH
if ($backup) {
    if ($backup.default_shell_existed -and $backup.default_shell_value) {
        New-Item -Path 'HKLM:\SOFTWARE\OpenSSH' -Force | Out-Null
        New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name 'DefaultShell' `
            -Value $backup.default_shell_value -PropertyType String -Force | Out-Null
        Write-Host '[*] DefaultShell do OpenSSH restaurado para o valor anterior.'
    } elseif (-not $backup.default_shell_existed) {
        Remove-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name 'DefaultShell' -ErrorAction SilentlyContinue
        Write-Host '[*] Propriedade DefaultShell removida (nao existia antes da instalacao).'
    }
}

# 4) Remocao opcional do usuario darckware (somente com -RemoveUser e backup comprovando criacao)
if ($RemoveUser) {
    if ($null -eq $backup -or $backup.darckware_user_existed) {
        Write-Host "[!] Usuario '$TARGET_USER' ja existia antes do instalador (ou sem backup); preservado por seguranca." -ForegroundColor Yellow
    } elseif (Get-LocalUser -Name $TARGET_USER -ErrorAction SilentlyContinue) {
        Remove-LocalUser -Name $TARGET_USER -ErrorAction Stop
        Write-Host "[*] Usuario local '$TARGET_USER' removido."
    }
} else {
    Write-Host "[*] Usuario '$TARGET_USER' preservado (use -RemoveUser para remover se foi criado pelo instalador)."
}

# 5) Desconexao opcional do Tailscale (somente com -LogoutTailscale)
if ($LogoutTailscale) {
    $tsExe = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path -LiteralPath $tsExe) {
        & $tsExe logout
        Write-Host '[*] Tailscale desconectado (logout).'
    }
} else {
    Write-Host '[*] Tailscale preservado (use -LogoutTailscale para desconectar).'
}

Write-Host '================================================'
Write-Host 'ROLLBACK CONCLUIDO'
Write-Host '================================================'
exit 0

# ==============================================================================
# DARCKWARE - REMOTE SUPPORT INSTALLER (Windows) v1.0.0
# Standalone, idempotent provisioning: Tailscale + OpenSSH + darckware + Firewall
# Compatible with Windows 10/11 and Windows Server 2019/2022/2025 (PS 5.1+ / 7+)
# ==============================================================================
# Note: No top-level param() block so ForgeHub's script renderer can prepend
# $TAILSCALE_AUTHKEY and $DARCKWARE_PASSWORD safely in hybrid mode.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$INSTALLER_VERSION = '1.0.0'
$TARGET_USER = 'darckware'
$TARGET_FULL_NAME = 'Darckware - Suporte Tecnico'
$TARGET_DESCRIPTION = 'Conta administrativa de suporte remoto'
$ADMIN_SID = 'S-1-5-32-544'
$TAILNET_CIDR = '100.64.0.0/10'
$FIREWALL_RULE_NAME = 'Darckware-SSH-Tailscale'
$DEFAULT_SHELL_PATH = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'

$STATE_DIR = Join-Path $env:ProgramData 'Darckware\RemoteSupport'
$TIMESTAMP = Get-Date -Format 'yyyyMMdd-HHmmss'
$LOG_FILE = Join-Path $STATE_DIR "install-$TIMESTAMP.log"
$BACKUP_FILE = Join-Path $STATE_DIR "backup-$TIMESTAMP.json"
$INITIAL_BACKUP_FILE = Join-Path $STATE_DIR 'initial-backup.json'
$LATEST_BACKUP_FILE = Join-Path $STATE_DIR 'latest-backup.json'

$script:SensitiveValues = New-Object System.Collections.Generic.List[string]
$script:TempFiles = New-Object System.Collections.Generic.List[string]
$script:ExitCode = 0
$script:LogReady = $false

function Register-SensitiveValue([string]$Value) {
    if (-not [string]::IsNullOrEmpty($Value)) {
        [void]$script:SensitiveValues.Add($Value)
    }
}

function Protect-LogText([string]$Text) {
    if ([string]::IsNullOrEmpty($Text)) { return '' }
    $clean = [regex]::Replace($Text, 'tskey-[A-Za-z0-9_-]+', '[REDACTED_AUTH_KEY]')
    foreach ($secret in $script:SensitiveValues) {
        if (-not [string]::IsNullOrEmpty($secret)) {
            $clean = $clean.Replace($secret, '[REDACTED]')
        }
    }
    return $clean
}

function Write-SafeLog([string]$Level, [string]$Message) {
    $sanitized = Protect-LogText $Message
    $line = "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] [$Level] $sanitized"
    if ($script:LogReady) {
        try {
            Add-Content -LiteralPath $LOG_FILE -Value $line -Encoding ASCII -ErrorAction SilentlyContinue
        } catch { }
    }
}

function Write-Step([string]$Message) {
    $sanitized = Protect-LogText $Message
    Write-Host "[*] $sanitized"
    Write-SafeLog 'INFO' $sanitized
}

function Write-Warn([string]$Message) {
    $sanitized = Protect-LogText $Message
    Write-Host "[!] $sanitized" -ForegroundColor Yellow
    Write-SafeLog 'WARN' $sanitized
}

function Write-Fail([string]$Message) {
    $sanitized = Protect-LogText $Message
    Write-Host "[ERRO] $sanitized" -ForegroundColor Red
    Write-SafeLog 'ERROR' $sanitized
}

function ConvertFrom-SecureStringPlain([System.Security.SecureString]$Secure) {
    if ($null -eq $Secure) { return '' }
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Initialize-StateDir {
    if (-not (Test-Path -LiteralPath $STATE_DIR)) {
        New-Item -ItemType Directory -Path $STATE_DIR -Force | Out-Null
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & icacls $STATE_DIR /inheritance:r /grant '*S-1-5-32-544:(OI)(CI)F' /grant '*S-1-5-18:(OI)(CI)F' 2>&1 | Out-Null
    } finally {
        $ErrorActionPreference = $prevEap
    }
    $script:LogReady = $true
}

function Test-PasswordComplexity([string]$Password) {
    if ([string]::IsNullOrEmpty($Password)) { return $false }
    if ($Password.Length -lt 12) { return $false }
    if ($Password -match '[\x00-\x1F]') { return $false }
    if ($Password -cnotmatch '[A-Z]') { return $false }
    if ($Password -cnotmatch '[a-z]') { return $false }
    if ($Password -notmatch '[0-9]') { return $false }
    if ($Password -notmatch '[^A-Za-z0-9]') { return $false }
    return $true
}

function Test-AuthKeyFormat([string]$Key) {
    if ([string]::IsNullOrWhiteSpace($Key)) { return $false }
    return ($Key -match '^tskey-[A-Za-z0-9_-]{8,}$')
}

function Get-LocalAdministratorsGroupName {
    $sid = New-Object System.Security.Principal.SecurityIdentifier($ADMIN_SID)
    return ($sid.Translate([System.Security.Principal.NTAccount]).Value -split '\\')[-1]
}

function Test-IsLocalAdmin([string]$UserName) {
    $groupName = Get-LocalAdministratorsGroupName
    try {
        $group = [ADSI]"WinNT://./$groupName,group"
        foreach ($m in @($group.Invoke('Members'))) {
            $name = $m.GetType().InvokeMember('Name', 'GetProperty', $null, $m, $null)
            if ($name -ieq $UserName) { return $true }
        }
        return $false
    } catch {
        return ($null -ne (Get-LocalGroupMember -SID $ADMIN_SID -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like "*\$UserName" }))
    }
}

function Test-IsTailnetIpv4([string]$Ip) {
    if ([string]::IsNullOrWhiteSpace($Ip)) { return $false }
    return ($Ip -match '^100\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}$')
}

function Test-SessionDependsOnTailscale {
    if ($env:SSH_CONNECTION) {
        $parts = $env:SSH_CONNECTION -split '\s+'
        if ($parts.Count -ge 1 -and (Test-IsTailnetIpv4 $parts[0])) { return $true }
        if ($parts.Count -ge 3 -and (Test-IsTailnetIpv4 $parts[2])) { return $true }
    }
    try {
        $remoteSessions = @(Get-NetTCPConnection -State Established -ErrorAction SilentlyContinue |
            Where-Object {
                ($_.LocalPort -eq 22 -or $_.LocalPort -eq 3389) -and
                ((Test-IsTailnetIpv4 $_.RemoteAddress) -or (Test-IsTailnetIpv4 $_.LocalAddress))
            })
        if ($remoteSessions.Count -gt 0) { return $true }
    } catch { }
    return $false
}

function Invoke-TailscaleCli([string]$TailscaleExe, [string[]]$TsArgs) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $raw = & $TailscaleExe @TsArgs 2>&1
        $code = $LASTEXITCODE
        $lines = @($raw | ForEach-Object { [string]$_ })
        return [pscustomobject]@{ ExitCode = $code; Lines = $lines; Text = ($lines -join "`n") }
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

function Get-TailscaleStatusObject([string]$TailscaleExe) {
    if (-not (Test-Path -LiteralPath $TailscaleExe)) { return $null }
    $res = Invoke-TailscaleCli $TailscaleExe @('status', '--json')
    if ($res.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($res.Text)) { return $null }
    try {
        return ($res.Text | ConvertFrom-Json)
    } catch {
        return $null
    }
}

function Wait-ServiceState([string]$Name, [string]$DesiredStatus, [int]$TimeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
        if ($svc -and [string]$svc.Status -eq $DesiredStatus) { return $true }
        Start-Sleep -Seconds 2
    }
    return $false
}

function Get-TailscaleInterfaceAlias([string]$KnownIp) {
    if (-not [string]::IsNullOrWhiteSpace($KnownIp)) {
        $exact = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -eq $KnownIp })
        if ($exact.Count -gt 0) { return [string]$exact[0].InterfaceAlias }
    }
    $named = @(Get-NetAdapter -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like '*Tailscale*' -or $_.InterfaceDescription -like '*Tailscale*' })
    if ($named.Count -gt 0) { return [string]$named[0].Name }
    $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { Test-IsTailnetIpv4 $_.IPAddress })
    if ($ips.Count -gt 0) { return [string]$ips[0].InterfaceAlias }
    return $null
}

function Invoke-TailscaleUpWithKeyFile([string]$TailscaleExe, [string]$KeyValue) {
    $keyFile = Join-Path $STATE_DIR ("ts-auth-" + [guid]::NewGuid().ToString('N') + ".key")
    [void]$script:TempFiles.Add($keyFile)
    try {
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($keyFile, $KeyValue, $utf8NoBom)
        return Invoke-TailscaleCli $TailscaleExe @('up', "--auth-key=file:$keyFile", '--unattended=true')
    } finally {
        Remove-Item -LiteralPath $keyFile -Force -ErrorAction SilentlyContinue
    }
}

function Save-PreInstallBackup {
    $defaultShellExisted = $false
    $defaultShellValue = $null
    if (Test-Path -LiteralPath 'HKLM:\SOFTWARE\OpenSSH') {
        $props = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\OpenSSH' -ErrorAction SilentlyContinue
        if ($null -ne $props -and $null -ne $props.PSObject.Properties['DefaultShell']) {
            $defaultShellExisted = $true
            $defaultShellValue = [string]$props.DefaultShell
        }
    }
    $openSshRule = Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
    $darckwareRule = Get-NetFirewallRule -Name $FIREWALL_RULE_NAME -ErrorAction SilentlyContinue
    $existingUser = Get-LocalUser -Name $TARGET_USER -ErrorAction SilentlyContinue
    $tsService = Get-Service -Name 'Tailscale' -ErrorAction SilentlyContinue
    $sshdService = Get-Service -Name 'sshd' -ErrorAction SilentlyContinue

    $snapshot = [ordered]@{
        version = $INSTALLER_VERSION
        timestamp = (Get-Date).ToString('o')
        hostname = $env:COMPUTERNAME
        default_shell_existed = $defaultShellExisted
        default_shell_value = $defaultShellValue
        openssh_firewall_rule_existed = ($null -ne $openSshRule)
        openssh_firewall_rule_enabled = if ($openSshRule) { [string]$openSshRule.Enabled -ieq 'True' } else { $false }
        darckware_firewall_rule_existed = ($null -ne $darckwareRule)
        darckware_user_existed = ($null -ne $existingUser)
        tailscale_service_existed = ($null -ne $tsService)
        sshd_service_existed = ($null -ne $sshdService)
    }
    $json = $snapshot | ConvertTo-Json -Depth 4
    Set-Content -LiteralPath $BACKUP_FILE -Value $json -Encoding ASCII
    Set-Content -LiteralPath $LATEST_BACKUP_FILE -Value $json -Encoding ASCII
    if (-not (Test-Path -LiteralPath $INITIAL_BACKUP_FILE)) {
        Set-Content -LiteralPath $INITIAL_BACKUP_FILE -Value $json -Encoding ASCII
    }
    Write-SafeLog 'INFO' "Backup salvo em $BACKUP_FILE"
}

function Invoke-DownloadWithRetry([string]$Uri, [string]$OutFile, [int]$MaxAttempts, [int]$TimeoutSec) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
        try {
            Write-Step "Baixando instalador oficial do Tailscale (tentativa $attempt de $MaxAttempts)..."
            Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $OutFile -TimeoutSec $TimeoutSec
            if ((Test-Path -LiteralPath $OutFile) -and (Get-Item -LiteralPath $OutFile).Length -gt 0) {
                return
            }
            throw 'Arquivo baixado vazio'
        } catch {
            Write-Warn "Falha no download (tentativa $attempt): $($_.Exception.Message)"
            if ($attempt -ge $MaxAttempts) { throw }
            Start-Sleep -Seconds (3 * $attempt)
        }
    }
}

$authKey = ''
$plainPassword = ''
$secAuthKey = $null
$secPassword = $null

$statusTailscale = 'FALHA'
$statusAuth = 'FALHA'
$tailscaleIp = 'N/A'
$tailscaleTags = 'nenhuma'
$statusSshServer = 'FALHA'
$statusSshClient = 'FALHA'
$statusPort22 = 'FALHA'
$statusFirewall = 'FALHA'
$statusUser = 'FALHA'
$statusPrivileges = 'FALHA'
$statusDefaultShell = 'FALHA'
$statusAutoStart = 'FALHA'
$userNote = ''
$osCaption = 'Windows'

try {
    try {
        $osInfo = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
        $osCaption = [string]$osInfo.Caption
    } catch {
        $osCaption = 'Windows'
    }

    Write-Host ''
    Write-Host '================================================'
    Write-Host '          DARCKWARE - REMOTE SUPPORT'
    Write-Host "                Installer v$INSTALLER_VERSION"
    Write-Host '================================================'
    Write-Host ''
    Write-Host "Sistema operacional: WINDOWS ($osCaption)"
    Write-Host "Hostname: $env:COMPUTERNAME"
    Write-Host ''

    # 1) Privilegios administrativos
    if (-not (Test-IsAdministrator)) {
        Write-Fail 'Privilegios administrativos obrigatorios. Execute o PowerShell como Administrador.'
        $script:ExitCode = 10
        exit 10
    }

    Initialize-StateDir
    Write-SafeLog 'INFO' "Iniciando ForgeHub Remote Support Installer v$INSTALLER_VERSION em $env:COMPUTERNAME ($osCaption)"

    # 2) Arquitetura suportada e protecao contra PowerShell 32-bit em Windows 64-bit
    if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
        Write-Fail 'Execute este instalador no PowerShell 64 bits (C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe), nao na versao x86.'
        $script:ExitCode = 15
        exit 15
    }
    $rawArch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $tsArch = switch -Regex ($rawArch) {
        '^ARM64$' { 'arm64' }
        '^(AMD64|x86_64)$' { 'amd64' }
        default { $null }
    }
    if (-not $tsArch) {
        Write-Fail "Arquitetura nao suportada: $rawArch"
        $script:ExitCode = 15
        exit 15
    }

    # 3) Verificar estado pre-existente para manter idempotencia
    $tsExe = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    $initialTsStatus = Get-TailscaleStatusObject $tsExe
    $tsAlreadyRunning = ($null -ne $initialTsStatus -and [string]$initialTsStatus.BackendState -eq 'Running')
    $userAlreadyExists = ($null -ne (Get-LocalUser -Name $TARGET_USER -ErrorAction SilentlyContinue))

    # 4) Captura hibrida de credenciais (pre-preenchidas ou interativas mascaradas)
    $providedAuthKey = if (Get-Variable -Name 'TAILSCALE_AUTHKEY' -ErrorAction SilentlyContinue) {
        [string](Get-Variable -Name 'TAILSCALE_AUTHKEY' -ValueOnly)
    } elseif ($env:TAILSCALE_AUTHKEY) {
        [string]$env:TAILSCALE_AUTHKEY
    } else { '' }
    $providedAuthKey = $providedAuthKey.Trim()

    $providedPassword = if (Get-Variable -Name 'DARCKWARE_PASSWORD' -ErrorAction SilentlyContinue) {
        [string](Get-Variable -Name 'DARCKWARE_PASSWORD' -ValueOnly)
    } elseif ($env:DARCKWARE_PASSWORD) {
        [string]$env:DARCKWARE_PASSWORD
    } else { '' }

    if (-not $tsAlreadyRunning) {
        if (-not [string]::IsNullOrWhiteSpace($providedAuthKey)) {
            $authKey = $providedAuthKey
            Write-Host 'Auth Key do Tailscale: **************** (fornecida)'
        } else {
            $secAuthKey = Read-Host -Prompt 'Auth Key do Tailscale' -AsSecureString
            $authKey = (ConvertFrom-SecureStringPlain $secAuthKey).Trim()
        }
        Register-SensitiveValue $authKey
        if (-not (Test-AuthKeyFormat $authKey)) {
            Write-Fail 'Auth Key do Tailscale invalida. Esperado formato tskey-...'
            $script:ExitCode = 20
            exit 20
        }
    } else {
        Write-Step 'Tailscale ja esta autenticado e conectado; preservando sessao atual.'
    }

    if (-not $userAlreadyExists) {
        if (-not [string]::IsNullOrEmpty($providedPassword)) {
            $plainPassword = $providedPassword
            Write-Host 'Senha do usuario darckware: **************** (fornecida)'
        } else {
            $secPassword = Read-Host -Prompt 'Senha do usuario darckware' -AsSecureString
            $plainPassword = ConvertFrom-SecureStringPlain $secPassword
        }
        Register-SensitiveValue $plainPassword
        if (-not (Test-PasswordComplexity $plainPassword)) {
            Write-Fail 'Senha do usuario darckware nao atende a politica (minimo 12 caracteres, maiuscula, minuscula, numero e simbolo).'
            $script:ExitCode = 20
            exit 20
        }
    } else {
        if (-not [string]::IsNullOrEmpty($providedPassword)) {
            Register-SensitiveValue $providedPassword
        }
        Write-Step "Usuario '$TARGET_USER' ja existe; a senha existente sera preservada."
    }

    Write-Host ''
    Write-Host 'Iniciando instalacao automatica...'
    Write-Host ''

    # 5) Backup das configuracoes antes de modificar o sistema
    Save-PreInstallBackup

    # 6) Tailscale (instalacao oficial validada + servico + autenticacao + tratamento 401)
    try {
        if (-not (Test-Path -LiteralPath $tsExe)) {
            $msiUrl = "https://pkgs.tailscale.com/stable/tailscale-setup-latest-$tsArch.msi"
            $msiPath = Join-Path $STATE_DIR "darckware-tailscale-$TIMESTAMP-$tsArch.msi"
            [void]$script:TempFiles.Add($msiPath)
            Invoke-DownloadWithRetry -Uri $msiUrl -OutFile $msiPath -MaxAttempts 3 -TimeoutSec 120

            Write-Step 'Validando assinatura digital do instalador Tailscale...'
            $sig = Get-AuthenticodeSignature -FilePath $msiPath
            if ($sig.Status -ne 'Valid' -or -not ($sig.SignerCertificate.Subject -match '(^|,\s*)CN=(")?Tailscale Inc\.?\2(,|$)')) {
                throw "Assinatura digital invalida ou fabricante inesperado (Status=$($sig.Status), Subject=$($sig.SignerCertificate.Subject))"
            }

            Write-Step 'Instalando Tailscale silenciosamente...'
            $proc = Start-Process -FilePath 'msiexec.exe' -Wait -PassThru `
                -ArgumentList "/i `"$msiPath`" /quiet /norestart TS_UNATTENDEDMODE=always"
            if ($proc.ExitCode -ne 0 -and $proc.ExitCode -ne 3010) {
                throw "msiexec retornou codigo $($proc.ExitCode)"
            }
            if (-not (Test-Path -LiteralPath $tsExe)) {
                throw 'Executavel tailscale.exe nao encontrado apos a instalacao'
            }
        } else {
            Write-Step 'Tailscale ja instalado.'
        }

        Set-Service -Name 'Tailscale' -StartupType Automatic
        $tsSvc = Get-Service -Name 'Tailscale' -ErrorAction Stop
        if ($tsSvc.Status -ne 'Running') {
            Start-Service -Name 'Tailscale'
        }
        if (-not (Wait-ServiceState -Name 'Tailscale' -DesiredStatus 'Running' -TimeoutSeconds 45)) {
            throw 'Servico Tailscale nao iniciou dentro do tempo limite'
        }
        $statusTailscale = 'OK'

        if (-not $tsAlreadyRunning) {
            Write-Step 'Autenticando na Tailnet em modo Unattended...'
            $upRes = Invoke-TailscaleUpWithKeyFile $tsExe $authKey
            if ($upRes.ExitCode -ne 0) {
                if ($upRes.Text -match '401 Unauthorized' -or $upRes.Text -match 'already in use by') {
                    Write-Warn 'Conflito de sessao Tailscale detectado (401 Unauthorized / em uso por outro usuario).'
                    if (Test-SessionDependsOnTailscale) {
                        Write-Fail 'A sessao atual parece depender da propria rede Tailscale. Nao e seguro reiniciar o servico remotamente.'
                        Write-Host 'Orientacao: execute este instalador localmente na maquina ou pela sessao proprietaria do Tailscale.' -ForegroundColor Yellow
                        $script:ExitCode = 31
                        exit 31
                    }
                    Write-Step 'Executando recuperacao segura do servico Tailscale (sem encerrar sessoes do Windows)...'
                    Stop-Service -Name 'Tailscale' -Force -ErrorAction SilentlyContinue
                    Get-Process -Name 'tailscale-ipn' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
                    Set-Service -Name 'Tailscale' -StartupType Automatic
                    Start-Service -Name 'Tailscale'
                    if (-not (Wait-ServiceState -Name 'Tailscale' -DesiredStatus 'Running' -TimeoutSeconds 45)) {
                        throw 'Servico Tailscale nao reiniciou durante recuperacao do erro 401'
                    }
                    Start-Sleep -Seconds 3
                    $upRes = Invoke-TailscaleUpWithKeyFile $tsExe $authKey
                    if ($upRes.ExitCode -ne 0) {
                        if ($upRes.Text -match '401 Unauthorized' -or $upRes.Text -match 'already in use by') {
                            Write-Fail 'Conflito de sessao Tailscale (401) persistiu apos reinicio do servico.'
                            Write-Host 'Orientacao: faca login na sessao do usuario proprietario do Tailscale no Windows e execute o procedimento novamente.' -ForegroundColor Yellow
                            $script:ExitCode = 31
                            exit 31
                        }
                        throw "tailscale up falhou apos recuperacao (codigo $($upRes.ExitCode)): $(Protect-LogText $upRes.Text)"
                    }
                } else {
                    throw "tailscale up falhou (codigo $($upRes.ExitCode)): $(Protect-LogText $upRes.Text)"
                }
            }
        }

        $finalTs = Get-TailscaleStatusObject $tsExe
        if ($null -eq $finalTs -or [string]$finalTs.BackendState -ne 'Running') {
            throw 'Tailscale nao confirmou estado Running apos autenticacao'
        }
        $ipRes = Invoke-TailscaleCli $tsExe @('ip', '-4')
        $ipCandidate = ($ipRes.Lines | Where-Object { Test-IsTailnetIpv4 $_.Trim() } | Select-Object -First 1)
        if (-not $ipCandidate) {
            throw 'Nao foi possivel obter endereco IPv4 atribuido pela Tailnet'
        }
        $tailscaleIp = $ipCandidate.Trim()
        if ($finalTs.Self -and $finalTs.Self.Tags -and @($finalTs.Self.Tags).Count -gt 0) {
            $tailscaleTags = (@($finalTs.Self.Tags) -join ', ')
        }
        $statusAuth = 'OK'
        Write-Step "Tailscale conectado: $tailscaleIp (tags: $tailscaleTags)"
    } catch {
        if ($script:ExitCode -eq 31) { exit 31 }
        Write-Fail "Falha no Tailscale: $($_.Exception.Message)"
        $script:ExitCode = 30
        exit 30
    }

    # 7) OpenSSH Server e Client
    try {
        Write-Step 'Verificando e instalando OpenSSH Server e Client...'
        if (-not (Get-Service -Name 'sshd' -ErrorAction SilentlyContinue)) {
            $capServer = Get-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0' -ErrorAction Stop
            if ($capServer.State -ne 'Installed') {
                Add-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0' -ErrorAction Stop | Out-Null
            }
        }
        $sshExePath = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
        if (-not (Test-Path -LiteralPath $sshExePath)) {
            $capClient = Get-WindowsCapability -Online -Name 'OpenSSH.Client~~~~0.0.1.0' -ErrorAction SilentlyContinue
            if ($capClient -and $capClient.State -ne 'Installed') {
                Add-WindowsCapability -Online -Name 'OpenSSH.Client~~~~0.0.1.0' -ErrorAction Stop | Out-Null
            }
        }

        Set-Service -Name 'sshd' -StartupType Automatic
        $sshdSvc = Get-Service -Name 'sshd' -ErrorAction Stop
        if ($sshdSvc.Status -ne 'Running') {
            Start-Service -Name 'sshd'
        }
        if (-not (Wait-ServiceState -Name 'sshd' -DesiredStatus 'Running' -TimeoutSeconds 30)) {
            throw 'Servico sshd nao entrou em execucao'
        }
        $statusSshServer = 'OK'

        if (Test-Path -LiteralPath $sshExePath) {
            $statusSshClient = 'OK'
        } else {
            $clientCapCheck = Get-WindowsCapability -Online -Name 'OpenSSH.Client~~~~0.0.1.0' -ErrorAction SilentlyContinue
            if ($clientCapCheck -and $clientCapCheck.State -eq 'Installed') { $statusSshClient = 'OK' }
        }

        $port22Ok = $false
        for ($i = 0; $i -lt 10; $i++) {
            $listeners = @(Get-NetTCPConnection -LocalPort 22 -State Listen -ErrorAction SilentlyContinue)
            if ($listeners.Count -gt 0) { $port22Ok = $true; break }
            Start-Sleep -Seconds 1
        }
        if (-not $port22Ok) {
            throw 'Porta TCP 22 nao esta em escuta'
        }
        $statusPort22 = 'OK'
    } catch {
        Write-Fail "Falha no OpenSSH: $($_.Exception.Message)"
        $script:ExitCode = 40
        exit 40
    }

    # 8) Usuario administrativo darckware (preservando senha se ja existir)
    try {
        Write-Step "Configurando usuario administrativo '$TARGET_USER'..."
        $existing = Get-LocalUser -Name $TARGET_USER -ErrorAction SilentlyContinue
        if ($null -eq $existing) {
            $securePw = ConvertTo-SecureString -String $plainPassword -AsPlainText -Force
            New-LocalUser -Name $TARGET_USER `
                -Password $securePw `
                -FullName $TARGET_FULL_NAME `
                -Description $TARGET_DESCRIPTION `
                -PasswordNeverExpires `
                -AccountNeverExpires | Out-Null
            $userNote = 'criado'
        } else {
            Enable-LocalUser -Name $TARGET_USER -ErrorAction SilentlyContinue
            $userNote = 'ja existia (senha preservada)'
        }

        if (-not (Test-IsLocalAdmin $TARGET_USER)) {
            $adminGroup = Get-LocalAdministratorsGroupName
            try {
                Add-LocalGroupMember -SID $ADMIN_SID -Member $TARGET_USER -ErrorAction Stop
            } catch {
                $prevEap = $ErrorActionPreference
                $ErrorActionPreference = 'Continue'
                try {
                    & net localgroup "$adminGroup" $TARGET_USER /add 2>&1 | Out-Null
                    $netCode = $LASTEXITCODE
                } finally {
                    $ErrorActionPreference = $prevEap
                }
                if ($netCode -ne 0) {
                    throw "Falha ao adicionar '$TARGET_USER' ao grupo $adminGroup (codigo $netCode)"
                }
            }
        }

        $verifyUser = Get-LocalUser -Name $TARGET_USER -ErrorAction Stop
        if (-not $verifyUser.Enabled) { throw "Usuario '$TARGET_USER' nao esta habilitado" }
        if (-not (Test-IsLocalAdmin $TARGET_USER)) { throw "Usuario '$TARGET_USER' nao consta no grupo Administradores ($ADMIN_SID)" }

        $statusUser = if ($userNote) { "OK ($userNote)" } else { 'OK' }
        $statusPrivileges = 'Administrador'
    } catch {
        Write-Fail "Falha ao configurar usuario '$TARGET_USER': $($_.Exception.Message)"
        $script:ExitCode = 50
        exit 50
    }

    # 9) PowerShell como shell padrao do OpenSSH
    try {
        Write-Step 'Configurando PowerShell como shell padrao do OpenSSH...'
        New-Item -Path 'HKLM:\SOFTWARE\OpenSSH' -Force | Out-Null
        New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name 'DefaultShell' `
            -Value $DEFAULT_SHELL_PATH -PropertyType String -Force | Out-Null
        $regVal = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\OpenSSH' -Name 'DefaultShell' -ErrorAction Stop).DefaultShell
        if ($regVal -ine $DEFAULT_SHELL_PATH -or -not (Test-Path -LiteralPath $DEFAULT_SHELL_PATH)) {
            throw "Validacao do DefaultShell falhou (valor atual: $regVal)"
        }
        $statusDefaultShell = 'PowerShell'
    } catch {
        Write-Fail "Falha ao configurar shell padrao PowerShell: $($_.Exception.Message)"
        $script:ExitCode = 70
        exit 70
    }

    # 10) Firewall Windows (regra Darckware-SSH-Tailscale somente pela interface Tailscale)
    try {
        Write-Step "Configurando Firewall Windows ($FIREWALL_RULE_NAME)..."
        $tsAlias = Get-TailscaleInterfaceAlias $tailscaleIp
        if (-not $tsAlias) {
            throw 'Nao foi possivel detectar dinamicamente a interface de rede do Tailscale'
        }

        $existingRule = Get-NetFirewallRule -Name $FIREWALL_RULE_NAME -ErrorAction SilentlyContinue
        if ($existingRule) {
            Remove-NetFirewallRule -Name $FIREWALL_RULE_NAME -ErrorAction Stop
        }
        New-NetFirewallRule `
            -Name $FIREWALL_RULE_NAME `
            -DisplayName $FIREWALL_RULE_NAME `
            -Description 'Permite SSH (TCP 22) exclusivamente pela interface e rede Tailscale (Darckware Remote Support)' `
            -Direction Inbound `
            -Protocol TCP `
            -LocalPort 22 `
            -InterfaceAlias $tsAlias `
            -RemoteAddress $TAILNET_CIDR `
            -Action Allow `
            -Profile Any | Out-Null

        # Desabilitar regra generica OpenSSH-Server-In-TCP se estiver ativa
        $genericSshRule = Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
        if ($genericSshRule -and [string]$genericSshRule.Enabled -ieq 'True') {
            Disable-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction Stop
            Write-Step 'Regra generica OpenSSH-Server-In-TCP desabilitada (backup salvo).'
        }

        # Auditar outras regras inbound TCP 22 sem apagar acessos customizados autorizados
        $otherSshRules = @(Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -ne $FIREWALL_RULE_NAME } |
            Where-Object {
                $pf = $_ | Get-NetFirewallPortFilter -ErrorAction SilentlyContinue
                $pf -and ([string]$pf.Protocol -in @('TCP', '6', 'Any')) -and
                (@($pf.LocalPort) -contains '22' -or @($pf.LocalPort) -contains 'Any')
            })
        if ($otherSshRules.Count -gt 0) {
            $names = ($otherSshRules | ForEach-Object { $_.Name }) -join ', '
            Write-Warn "Regras SSH adicionais encontradas e preservadas para revisao manual: $names"
        }

        $verifiedRule = Get-NetFirewallRule -Name $FIREWALL_RULE_NAME -ErrorAction Stop
        if ([string]$verifiedRule.Enabled -ine 'True') {
            throw "Regra $FIREWALL_RULE_NAME nao esta habilitada"
        }
        $statusFirewall = "OK (interface: $tsAlias)"
    } catch {
        Write-Fail "Falha ao configurar Firewall Windows: $($_.Exception.Message)"
        $script:ExitCode = 60
        exit 60
    }

    # 11) Validacao de inicializacao automatica
    try {
        $tsStart = (Get-CimInstance -ClassName Win32_Service -Filter "Name='Tailscale'").StartMode
        $sshStart = (Get-CimInstance -ClassName Win32_Service -Filter "Name='sshd'").StartMode
        if ($tsStart -eq 'Auto' -and $sshStart -eq 'Auto') {
            $statusAutoStart = 'OK'
        } else {
            throw "Inicializacao automatica incompleta (Tailscale=$tsStart, sshd=$sshStart)"
        }
    } catch {
        Write-Fail "Validacao pos-instalacao falhou: $($_.Exception.Message)"
        $script:ExitCode = 70
        exit 70
    }

    # 12) Relatorio final padronizado
    Write-Host ''
    Write-Host '================================================'
    Write-Host '          DARCKWARE - REMOTE SUPPORT'
    Write-Host '================================================'
    Write-Host ''
    Write-Host "Sistema operacional.....: $osCaption"
    Write-Host "Hostname................: $env:COMPUTERNAME"
    Write-Host "Tailscale...............: $statusTailscale"
    Write-Host "Autenticacao............: $statusAuth"
    Write-Host "IP Tailscale............: $tailscaleIp"
    Write-Host "Tags....................: $tailscaleTags"
    Write-Host "OpenSSH Server..........: $statusSshServer"
    Write-Host "OpenSSH Client..........: $statusSshClient"
    Write-Host "Porta TCP 22............: $statusPort22"
    Write-Host "Firewall................: $statusFirewall"
    Write-Host "Usuario darckware.......: $statusUser"
    Write-Host "Privilegios.............: $statusPrivileges"
    Write-Host "Shell padrao............: $statusDefaultShell"
    Write-Host "Inicializacao automatica: $statusAutoStart"
    Write-Host "Validacao local.........: OK"
    Write-Host "Validacao remota........: PENDENTE (testar a partir de dispositivo autorizado na Tailnet)"
    Write-Host ''
    Write-Host 'RESULTADO: INSTALACAO CONCLUIDA'
    Write-Host ''
    Write-Host 'Acesso remoto:'
    Write-Host ''
    Write-Host "ssh $TARGET_USER@$tailscaleIp"
    Write-Host ''
    Write-Host "Log (sem credenciais): $LOG_FILE"
    Write-Host "Backup para rollback : $BACKUP_FILE"
    Write-Host '================================================'
    Write-SafeLog 'INFO' "Instalacao concluida com sucesso. IP Tailscale: $tailscaleIp"
    $script:ExitCode = 0
} finally {
    # Limpeza segura de variaveis sensiveis e arquivos temporarios
    foreach ($tmp in $script:TempFiles) {
        if ($tmp -and (Test-Path -LiteralPath $tmp)) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
    }
    $authKey = $null
    $plainPassword = $null
    $providedAuthKey = $null
    $providedPassword = $null
    if ($null -ne $secAuthKey) { $secAuthKey.Dispose(); $secAuthKey = $null }
    if ($null -ne $secPassword) { $secPassword.Dispose(); $secPassword = $null }
    Remove-Variable -Name 'TAILSCALE_AUTHKEY' -ErrorAction SilentlyContinue
    Remove-Variable -Name 'DARCKWARE_PASSWORD' -ErrorAction SilentlyContinue
    $env:TAILSCALE_AUTHKEY = $null
    $env:DARCKWARE_PASSWORD = $null
    $script:SensitiveValues.Clear()
    [GC]::Collect()
}

exit $script:ExitCode

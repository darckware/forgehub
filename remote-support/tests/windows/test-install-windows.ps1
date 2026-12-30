# ==============================================================================
# Verification script for install-windows.ps1 and rollback-windows.ps1
# Run on Windows PowerShell 5.1+ or PowerShell 7+:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\test-install-windows.ps1
# ==============================================================================
$ErrorActionPreference = 'Stop'

$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$installerPath = Join-Path $root 'installers\windows\install-windows.ps1'
$rollbackPath = Join-Path $root 'rollback\rollback-windows.ps1'
$checksumsPath = Join-Path $root 'checksums.sha256'

$failures = 0
function Assert-True([bool]$Condition, [string]$Message) {
    if ($Condition) {
        Write-Host "[PASS] $Message" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] $Message" -ForegroundColor Red
        $script:failures++
    }
}

# 1) Parse both scripts with PowerShell AST parser (zero syntax errors)
foreach ($file in @($installerPath, $rollbackPath)) {
    $tokens = $null
    $errors = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile($file, [ref]$tokens, [ref]$errors)
    Assert-True ($errors.Count -eq 0) "AST syntax check clean: $(Split-Path -Leaf $file)"
    if ($errors.Count -gt 0) {
        $errors | ForEach-Object { Write-Host "  Line $($_.Extent.StartLineNumber): $($_.Message)" -ForegroundColor Red }
    }
}

# 2) Verify critical Mission v1.0 requirements in install-windows.ps1
$content = Get-Content -LiteralPath $installerPath -Raw
Assert-True ($content -notmatch '(?m)^\s*param\s*\(') 'No top-level param() block (compatible with ForgeHub render_script prelude)'
Assert-True ($content -match 'Get-AuthenticodeSignature') 'Validates Authenticode signature of Tailscale MSI'
Assert-True ($content -match 'Tailscale Inc') 'Validates Tailscale publisher'
Assert-True ($content -match '--unattended=true') 'Enables Tailscale Unattended mode'
Assert-True ($content -match '401 Unauthorized' -and $content -match 'tailscale-ipn') 'Handles 401 session conflict with tailscale-ipn recovery'
Assert-True ($content -match 'Test-SessionDependsOnTailscale') 'Verifies session does not depend on Tailscale before restarting service'
Assert-True ($content -match 'OpenSSH\.Server~~~~0\.0\.1\.0' -and $content -match 'OpenSSH\.Client~~~~0\.0\.1\.0') 'Installs OpenSSH Server and Client natively'
Assert-True ($content -match 'S-1-5-32-544') 'Uses Administrators group SID S-1-5-32-544'
Assert-True ($content -match 'HKLM:\\SOFTWARE\\OpenSSH' -and $content -match 'DefaultShell') 'Sets PowerShell as default OpenSSH shell'
Assert-True ($content -match 'Darckware-SSH-Tailscale' -and $content -match '100\.64\.0\.0/10') 'Creates Darckware-SSH-Tailscale firewall rule'
Assert-True ($content -match 'OpenSSH-Server-In-TCP') 'Disables generic OpenSSH-Server-In-TCP rule when active'
Assert-True ($content -match 'Read-Host.*-AsSecureString') 'Prompts masked credentials in interactive mode'

# 3) Verify SHA-256 checksums
foreach ($line in (Get-Content -LiteralPath $checksumsPath)) {
    if ($line -match '^([0-9a-f]{64})\s+(.+)$') {
        $expected = $Matches[1].ToLowerInvariant()
        $rel = $Matches[2].Trim() -replace '/', '\'
        $full = Join-Path $root $rel
        $actual = (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash.ToLowerInvariant()
        Assert-True ($actual -eq $expected) "SHA-256 matches: $rel"
    }
}

if ($failures -gt 0) {
    Write-Host "Failed: $failures" -ForegroundColor Red
    exit 1
}
Write-Host 'All Windows installer verification checks passed.' -ForegroundColor Green
exit 0

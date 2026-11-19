param(
    [Parameter(Mandatory)][string]$PackageRoot,
    [Parameter(Mandatory)][string]$Stage,
    [Parameter(Mandatory)][string]$Report
)

$ErrorActionPreference = 'Stop'
Start-Transcript -LiteralPath $Report
try {
    $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'The service rehearsal requires an elevated administrator token.'
    }
    $service = 'AX206DashboardEngine'
    $data = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'SigmaRecon\AX206 Dashboard'
    if ((Get-Service -Name $service -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath $data)) {
        throw 'Use the manual runbook for an existing service or retained ProgramData installation.'
    }
    $desktopProcesses = @(Get-CimInstance Win32_Process -Filter "Name LIKE 'python%.exe'" | Where-Object {
        $_.CommandLine -match 'ax206_dashboard[./\\](engine|launch|ui)\b|ax206_dashboard["\x27]?\s+ui\b'
    })
    if ($desktopProcesses.Count) {
        throw 'Close the running Studio and its desktop engine before the rehearsal.'
    }
    $python = Join-Path $PackageRoot 'runtime\python.exe'
    function Invoke-Manager {
        & $python -I -B -m ax206_dashboard.service_manage @args
        if ($LASTEXITCODE -ne 0) { throw "Service management failed for $args" }
    }
    $expected = Get-Content -LiteralPath (Join-Path $Stage 'state\agent-identity.json') -Raw | ConvertFrom-Json
    $verification = Join-Path $data 'state\service-verification.json'
    function Read-Verification([string]$Phase, [string[]]$Keys) {
        $deadline = (Get-Date).AddSeconds(25)
        do {
            $current = $null
            try {
                $current = Get-Content -LiteralPath $verification -Raw -ErrorAction Stop | ConvertFrom-Json
            } catch [System.Management.Automation.ItemNotFoundException] {
            } catch [System.IO.IOException] {
            }
            if ($current -and $current.phase -eq $Phase -and @($current.usb.PSObject.Properties).Count -eq $Keys.Count) {
                foreach ($key in $Keys) {
                    $outcome = $current.usb.PSObject.Properties[$key].Value
                    if (!$outcome.discovered -or !$outcome.written -or !$outcome.released) {
                        throw "Probe failed for $key. $($outcome | ConvertTo-Json -Compress)"
                    }
                }
                if ($current.identity.account_sid -ne 'S-1-5-19' -or !$current.identity.service_sid_enabled -or
                    !$current.read_write_check -or $current.agent_id -ne $expected.agent_id -or
                    $current.saved_panels -ne 2 -or $current.mosaic_active -or $current.active_designers.Count) {
                    throw "Service token, imported data or Stop intent did not match. $($current | ConvertTo-Json -Compress -Depth 5)"
                }
                $current | ConvertTo-Json -Depth 5 | Out-Host
                return $current
            }
            Start-Sleep -Milliseconds 250
        } while ((Get-Date) -lt $deadline)
        throw "Service verification did not reach $Phase with the expected probe results."
    }
    $installed = $false
    try {
        Invoke-Manager install --stage $Stage
        $installed = $true
        Invoke-Manager start
        $baseline = Read-Verification -Phase running -Keys @()
        Invoke-Manager stop
        $null = Read-Verification -Phase stopped -Keys @()
        Invoke-Manager probe --panel 'port:2:8.1'
        Invoke-Manager start
        $null = Read-Verification -Phase running -Keys @('port:2:8.1')
        Invoke-Manager stop
        Invoke-Manager probe --panel 'port:2:8.1' --panel 'port:2:8.4'
        Invoke-Manager start
        $null = Read-Verification -Phase running -Keys @('port:2:8.1','port:2:8.4')
        Invoke-Manager stop
        $null = Read-Verification -Phase stopped -Keys @('port:2:8.1','port:2:8.4')
        Invoke-Manager probe
        Invoke-Manager restart
        $null = Read-Verification -Phase running -Keys @()
        Invoke-Manager uninstall
        $installed = $false
        Invoke-Manager install
        $installed = $true
        Invoke-Manager start
        $reinstalled = Read-Verification -Phase running -Keys @()
        if ($reinstalled.draft_widgets -ne $baseline.draft_widgets) { throw 'The retained draft changed.' }
        Write-Host 'LocalService, import, file replacement, AX206 probes and retention checks passed.'
    } finally {
        if ($installed) { Invoke-Manager uninstall }
    }
} finally {
    Stop-Transcript
}

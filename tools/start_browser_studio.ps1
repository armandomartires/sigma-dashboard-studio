param(
    [Parameter(Mandatory = $true)][string]$PackageRoot,
    [string]$Stage
)

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Open PowerShell as administrator, then run this command again.'
}

$package = (Resolve-Path -LiteralPath $PackageRoot).Path
$python = Join-Path $package 'runtime\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'PackageRoot must point to a built AX206 service package.'
}

$service = Get-Service -Name 'AX206DashboardEngine' -ErrorAction SilentlyContinue
if ($null -eq $service) {
    $installOptions = @('install', '--package', $package)
    $retained = Join-Path $env:ProgramData 'SigmaRecon\AX206 Dashboard'
    if (Test-Path -LiteralPath $retained) {
        Write-Host 'Installing with the retained service library and settings.'
    } else {
        if (-not $Stage) {
            throw 'A first installation requires -Stage pointing to an imported service data copy.'
        }
        $stagePath = (Resolve-Path -LiteralPath $Stage).Path
        $installOptions += @('--stage', $stagePath)
        Write-Host 'Installing with the staged library copy.'
    }
    & $python -I -B -m ax206_dashboard.service_manage @installOptions
    if ($LASTEXITCODE -ne 0) {
        throw 'Service installation failed. The service was not started.'
    }
}

& $python -I -B -m ax206_dashboard.service_manage start
if ($LASTEXITCODE -ne 0) {
    throw 'The service could not start. Close desktop Studio if it owns the panels, then retry.'
}
& $python -I -B -m ax206_dashboard.service_manage browser-access
if ($LASTEXITCODE -ne 0) {
    throw 'The running service did not provide browser access. Check service status and logs.'
}

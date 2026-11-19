param(
    [Parameter(Mandatory)][ValidateSet('Arm','Boot','Left','Right','Finish')][string]$Phase,
    [Parameter(Mandatory)][string]$PackageRoot,
    [Parameter(Mandatory)][string]$Evidence,
    [switch]$AlreadyUnplugged
)

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (!([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run the qualification in an elevated Windows shell.'
}
$service = 'AX206DashboardEngine'
$data = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'SigmaRecon\AX206 Dashboard'
$python = Join-Path $PackageRoot 'runtime\python.exe'
$keys = @('port:2:8.1','port:2:8.4')
$null = New-Item -Path $Evidence -ItemType Directory -Force
$marker = Join-Path $Evidence 'armed.json'
Start-Transcript -LiteralPath (Join-Path $Evidence ($Phase.ToLowerInvariant() + '.txt')) | Out-Null

function Manager {
    & $python -I -B -m ax206_dashboard.service_manage @args
    if ($LASTEXITCODE -ne 0) { throw "Service management failed for $args." }
}

function Connect-Studio {
    $access = @(Manager browser-access)
    $script:url = $access[0].TrimEnd('/') + '/api/v1'
    $script:origin = $access[0].TrimEnd('/')
    $login = Invoke-RestMethod -Uri "$url/session" -Method Post -Headers @{Origin=$origin} `
        -ContentType 'application/json' -Body (@{access_code=$access[1]} | ConvertTo-Json) -TimeoutSec 6
    $script:headers = @{Authorization=('Bearer ' + $login.token)}
}

function Status {
    Invoke-RestMethod -Uri "$url/status" -Headers $headers -TimeoutSec 6
}

function Send-Command([string]$Command, [hashtable]$Data) {
    $snapshot = Status
    $Data.epoch = $snapshot.epoch
    $Data.revision = $snapshot.revision
    $authorization = $headers + @{Origin=$origin; 'Idempotency-Key'=[guid]::NewGuid().ToString()}
    $null = Invoke-RestMethod -Uri "$url/$Command" -Method Post -Headers $authorization `
        -ContentType 'application/json' -Body ($Data | ConvertTo-Json -Depth 6) -TimeoutSec 8
}

function Panel($Status, [string]$Key) {
    $row = @($Status.panels | Where-Object { $_.display_ref.device_key -eq $Key })
    if ($row.Count -ne 1) { throw "Expected one saved panel at $Key." }
    $row[0]
}

function Boot-Time {
    (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
}

function Wait-Status([scriptblock]$Check, [int]$Seconds, [string]$Failure) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    do {
        $sample = Status
        if (& $Check $sample) { return $sample }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $deadline)
    throw $Failure
}

try {
    if ($Phase -eq 'Arm') {
        if (Test-Path -LiteralPath $marker) { throw 'This evidence folder already has an armed rehearsal.' }
        $desktop = @(Get-CimInstance Win32_Process -Filter "Name LIKE 'python%.exe'" | Where-Object {
            $_.CommandLine -match 'ax206_dashboard[./\\](engine|launch|ui)\b|ax206_dashboard["\x27]?\s+ui\b'
        })
        if ($desktop.Count -or (Get-Service -Name $service -ErrorAction SilentlyContinue)) {
            throw 'Close Studio and leave the AX206 service uninstalled before arming the controlled rehearsal.'
        }
        $assignmentFile = Join-Path $data 'library\layouts\assignments.json'
        $retained = Get-Content -LiteralPath $assignmentFile -Raw | ConvertFrom-Json
        if ($retained.mosaic -or @($retained.targets.PSObject.Properties).Count) {
            throw 'The retained copy already has active assignments. Preserve them before rehearsing.'
        }
        Manager install
        $armed = $false
        try {
            Manager probe
            Manager start
            Connect-Studio
            $before = Status
            $design = (Invoke-RestMethod -Uri "$url/designs" -Headers $headers -TimeoutSec 6).designs | Select-Object -First 1
            if (!$design) { throw 'The retained library contains no saved designs.' }
            foreach ($key in $keys) {
                Send-Command push @{display_ref=(Panel $before $key).display_ref; design_id=$design.id}
            }
            $null = Wait-Status { param($s) !( @($s.panels | Where-Object { !$_.attached -or !$_.last_write }).Count ) } `
                20 'Both panels did not accept baseline frames.'
            $live = Status
            foreach ($key in $keys) {
                $prior = (Panel $live $key).last_write
                $next = Wait-Status { param($s) (Panel $s $key).last_write -ne $prior } 10 "Output did not advance on $key."
                Write-Host "$((Panel $next $key).name) $key accepted consecutive frames."
            }
            Manager delayed-start
            [ordered]@{boot_utc=(Boot-Time).ToUniversalTime().ToString('o'); armed_utc=[DateTime]::UtcNow.ToString('o');
                agent_id=$live.agent.agent_id; design=$design.name; revision=$live.revision;
                panels=@($live.panels | ForEach-Object { @{key=$_.display_ref.device_key; name=$_.name} })} |
                ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $marker -Encoding UTF8
            $armed = $true
            Write-Host 'ARMED. Both assignments are saved and delayed startup is enabled.'
        } finally {
            if (!$armed) {
                if ($headers) { try { Send-Command stop @{} } catch { Write-Host $_ } }
                Manager uninstall
            }
        }
        return
    }

    $preflight = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
    Connect-Studio
    $current = Status
    if ($current.agent.agent_id -ne $preflight.agent_id) { throw 'The running service has a different installation identity.' }
    if ($Phase -eq 'Boot') {
        $boot = Boot-Time
        if ($boot.ToUniversalTime() -le [DateTimeOffset]::Parse($preflight.boot_utc).UtcDateTime) {
            throw 'Windows has not completed a new boot since setup.'
        }
        $cold = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Boot'; Id=27;
            StartTime=$boot.AddSeconds(-30)} -MaxEvents 1
        $bootType = ([xml]$cold.ToXml()).Event.EventData.Data | Where-Object Name -eq 'BootType' | Select-Object -First 1
        if ([int]$bootType.'#text' -ne 0 -or !$bootType) { throw 'Windows did not record a full boot.' }
        $first = Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4624; StartTime=$boot} -Oldest | Where-Object {
            $fields = @{}
            foreach ($field in ([xml]$_.ToXml()).Event.EventData.Data) { $fields[$field.Name] = $field.'#text' }
            $fields.LogonType -in @('2','10','11','12') -and $fields.TargetUserSid -match '^S-1-(5-21|12-1)-'
        } | Select-Object -First 1
        if (!$first) { throw 'There is no matching interactive sign-in audit event for this boot.' }
        Write-Host "Full boot $($boot.ToString('o')). First interactive sign-in record $($first.RecordId) at $($first.TimeCreated.ToString('o'))."
        $lines = Get-Content -LiteralPath (Join-Path $data 'logs\ax206-engine.log')
        foreach ($key in $keys) {
            $row = Panel $current $key
            if ($row.assignment -ne 'dashboard') { throw "Assignment did not restore at $key." }
            $pattern = '^([0-9-]{10} [0-9:.]{12}) .* _report_change ' + [regex]::Escape($row.name) + ': frame delivered$'
            $writes = @($lines | ForEach-Object {
                if ($_ -match $pattern) {
                    $time = [DateTime]::ParseExact($Matches[1], 'yyyy-MM-dd HH:mm:ss.fff', [Globalization.CultureInfo]::InvariantCulture)
                    if ($time -ge $boot -and $time -lt $first.TimeCreated) { $time }
                }
            })
            if (!$writes.Count) { throw "There is no accepted frame before sign-in at $key." }
            Write-Host "$($row.name) $key accepted before sign-in at $($writes[0].ToString('o'))."
        }
        Write-Host 'PASS Cold boot without sign-in.'
    } elseif ($Phase -in @('Left','Right')) {
        $index = if ($Phase -eq 'Left') { 0 } else { 1 }
        $chosen = $keys[$index]
        $other = $keys[1 - $index]
        if ($AlreadyUnplugged -and (!(Panel $current $other).attached -or (Panel $current $chosen).attached)) {
            throw 'Expected the selected panel to be unplugged and its peer attached.'
        }
        if (!$AlreadyUnplugged -and (!(Panel $current $chosen).attached -or !(Panel $current $other).attached)) {
            throw 'Both panels must start attached.'
        }
        $removed = $current
        if (!$AlreadyUnplugged) {
            Write-Host "READY. Unplug only $Phase ($chosen). Leave it unplugged until the next instruction."
            $removed = Wait-Status { param($s) !(Panel $s $chosen).attached } 120 "No detach observed at $chosen."
        }
        $peerWrite = (Panel $removed $other).last_write
        $continued = Wait-Status { param($s) !(Panel $s $chosen).attached -and (Panel $s $other).attached -and
            (Panel $s $other).last_write -and (Panel $s $other).last_write -ne $peerWrite } `
            16 "The other panel did not advance while $chosen was unplugged."
        $oldWrite = (Panel $continued $chosen).last_write
        Write-Host "Peer $other accepted a new frame at $((Panel $continued $other).last_write). Reconnect $Phase to $chosen now."
        $resumed = Wait-Status { param($s) (Panel $s $chosen).attached -and (Panel $s $chosen).last_write -and
            (Panel $s $chosen).last_write -ne $oldWrite -and (Panel $s $other).attached } 300 "No resumed write at $chosen."
        Write-Host "PASS $Phase replug. Newly accepted frame at $((Panel $resumed $chosen).last_write)."
    } else {
        Send-Command stop @{}
        if (@((Status).panels | Where-Object assignment).Count) { throw 'The Stop command left an active assignment.' }
        Manager uninstall
        Write-Host 'Closed rehearsal. Service removed and imported data retained with output stopped.'
    }
} catch {
    Write-Host ($_ | Out-String)
    throw
} finally {
    Stop-Transcript | Out-Null
}

# First-run check on a real Windows machine, used by the GitHub build. Run as Administrator from the repository root.
# Installs the deploy folder as a Scheduled Task with a dead router address, so it can't send SMS.
$ErrorActionPreference = "Stop"
$dir = "C:\SMSGateway"
New-Item -ItemType Directory -Force "$dir\alarm" | Out-Null
Copy-Item deploy\* $dir
'{"alarm_dir":"C:\\SMSGateway\\alarm","rut_url":"https://127.0.0.1:9","rut_user":"x","rut_password":"x"}' |
    Set-Content "$dir\config.json" -Encoding Ascii
try {
    powershell -ExecutionPolicy Bypass -File "$dir\install-service.ps1"
    if ($LASTEXITCODE) { throw "install-service.ps1 failed" }

    $base = "http://localhost:8000"
    foreach ($i in 1..60) {
        try { Invoke-WebRequest "$base/login" -UseBasicParsing -TimeoutSec 2 | Out-Null; break }
        catch { if ($i -eq 60) { throw "The console didn't start" }; Start-Sleep 2 }
    }
    Write-Host "Task state: $((Get-ScheduledTask 'SMS Gateway').State)"
    if ((Get-NetFirewallRule -DisplayName "SMS Gateway").Enabled -ne "True") { throw "Firewall rule missing" }

    Invoke-WebRequest "$base/login" -Method Post -Body @{username = "admin"; password = "admin123"} `
        -SessionVariable web -UseBasicParsing | Out-Null
    foreach ($p in "/", "/incidents", "/messages", "/alarm-groups", "/rules", "/people", "/settings", "/settings/browse") {
        $code = (Invoke-WebRequest "$base$p" -WebSession $web -UseBasicParsing).StatusCode
        Write-Host "$code $p"
    }
    $drives = (Invoke-WebRequest "$base/settings/browse" -WebSession $web -UseBasicParsing).Content | ConvertFrom-Json
    Write-Host "Drives: $($drives.folders.path -join ', ')"
    if ($drives.folders.path -notcontains "C:\") { throw "Browse didn't list drive C:" }

    # A real-format alarm line: UTF-16 with BOM, CRLF, 28 fields, in the site's time zone (Asia/Jakarta)
    $now = [DateTime]::UtcNow.AddHours(7)
    $inv = [Globalization.CultureInfo]::InvariantCulture
    $line = "005|$($now.ToString('dd/MM/yyyy', $inv))|$($now.ToString('HH:mm:ss.fff', $inv))|rSMOKE|Smoke test alarm|1|1|28.000000|1|0|a|2|1|          |            |          |            |x| |x| |0.000000|-420|0|1:0:0:2| ||"
    $file = "$dir\alarm\al$($now.ToString('yyMMdd', $inv)).alh"
    [IO.File]::WriteAllText($file, "Alarm Summary`r`n`r`n", [Text.Encoding]::Unicode)
    Start-Sleep 3  # the first read of a new file starts at its end
    [IO.File]::AppendAllText($file, "$line`r`n", [Text.Encoding]::Unicode)
    foreach ($i in 1..15) {
        $page = (Invoke-WebRequest "$base/incidents" -WebSession $web -UseBasicParsing).Content
        if ($page -match "Smoke test alarm") { break }
        if ($i -eq 15) { throw "The alarm line didn't become an incident" }
        Start-Sleep 2
    }
    Write-Host "Alarm line became an incident"
    $xlsx = Invoke-WebRequest "$base/incidents/export" -WebSession $web -UseBasicParsing
    if ($xlsx.RawContentLength -lt 1000) { throw "Excel export looks empty" }
    Write-Host "Excel export: $($xlsx.RawContentLength) bytes"
}
finally {
    if (Test-Path "$dir\logs\gateway.log") { Get-Content "$dir\logs\gateway.log" -Tail 25 }
}

powershell -ExecutionPolicy Bypass -File "$dir\uninstall-service.ps1"
foreach ($f in "smsgw.db", "config.json", "logs\gateway.log") {
    if (-not (Test-Path "$dir\$f")) { throw "Uninstall lost $f" }
}
if (Get-ScheduledTask "SMS Gateway" -ErrorAction SilentlyContinue) { throw "Uninstall left the task" }
Write-Host "Smoke test passed"

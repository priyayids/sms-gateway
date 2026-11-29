# First-run check on a real Windows machine, used by the GitHub build. Run as Administrator from the repository root.
# Installs by running the exe the way a double-click does, with a dead router address, so it can't send SMS.
$ErrorActionPreference = "Stop"
$dir = "C:\SMSGateway"
function Invoke-Exe($exe, $arguments = @()) {
    $p = if ($arguments) { Start-Process $exe -ArgumentList $arguments -PassThru } else { Start-Process $exe -PassThru }
    if (-not $p.WaitForExit(180000)) { throw "$exe $arguments is stuck, probably on an error message" }
    if ($p.ExitCode) { throw "$exe $arguments exited with $($p.ExitCode)" }
}
New-Item -ItemType Directory -Force "$dir\alarm" | Out-Null
'{"alarm_dir":"C:\\SMSGateway\\alarm","rut_url":"https://127.0.0.1:9","rut_user":"x","rut_password":"x"}' |
    Set-Content "$dir\config.json" -Encoding Ascii
try {
    Invoke-Exe (Resolve-Path deploy\sms-gateway.exe)
    foreach ($link in "$env:PUBLIC\Desktop\SMS Gateway.lnk", "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\SMS Gateway\Stop SMS Gateway.lnk") {
        if (-not (Test-Path $link)) { throw "Missing shortcut: $link" }
    }
    if ((Get-Acl "$dir\config.json").AccessToString -match "BUILTIN\\Users") { throw "Normal users can read config.json" }

    $base = "http://localhost:8001"
    foreach ($i in 1..60) {
        try { Invoke-WebRequest "$base/login" -UseBasicParsing -TimeoutSec 2 | Out-Null; break }
        catch { if ($i -eq 60) { throw "The console didn't start" }; Start-Sleep 2 }
    }
    Write-Host "Task state: $((Get-ScheduledTask 'SMS Gateway').State)"
    if ((Get-NetFirewallRule -DisplayName "SMS Gateway").Enabled -ne "True") { throw "Firewall rule missing" }

    Invoke-WebRequest "$base/login" -Method Post -Body @{username = "superadmin"; password = "superadmin123"} `
        -SessionVariable web -UseBasicParsing | Out-Null
    # a default password opens only /account: change it, or every page below is the Account page
    Invoke-WebRequest "$base/account/password" -Method Post -WebSession $web -UseBasicParsing `
        -Body @{current = "superadmin123"; new = "smoke-pass1"; new2 = "smoke-pass1"} | Out-Null
    foreach ($p in "/", "/incidents", "/messages", "/alarm-groups", "/alarm-groups/summary", "/people", "/settings", "/settings/browse") {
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

# Crash the server: the supervisor must bring it back
Get-CimInstance Win32_Process -Filter "Name='sms-gateway.exe'" | Where-Object CommandLine -match '--serve' |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep 3
foreach ($i in 1..60) {
    try { Invoke-WebRequest "http://localhost:8001/login" -UseBasicParsing -TimeoutSec 2 | Out-Null; break }
    catch { if ($i -eq 60) { throw "The console didn't come back after a crash" }; Start-Sleep 2 }
}
Write-Host "Restarted after a crash"

# A second run is an update: the data must survive and the console must come back
Invoke-Exe (Resolve-Path deploy\sms-gateway.exe)
foreach ($i in 1..60) {
    try { Invoke-WebRequest "http://localhost:8001/login" -UseBasicParsing -TimeoutSec 2 | Out-Null; break }
    catch { if ($i -eq 60) { throw "The console didn't start after the update" }; Start-Sleep 2 }
}

Invoke-Exe "$dir\sms-gateway.exe" "--uninstall"
if (Test-Path "$env:PUBLIC\Desktop\SMS Gateway.lnk") { throw "Uninstall left the desktop shortcut" }
foreach ($f in "smsgw.db", "config.json", "logs\gateway.log") {
    if (-not (Test-Path "$dir\$f")) { throw "Uninstall lost $f" }
}
if (Get-ScheduledTask "SMS Gateway" -ErrorAction SilentlyContinue) { throw "Uninstall left the task" }
Write-Host "Smoke test passed"

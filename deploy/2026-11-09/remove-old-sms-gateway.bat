@echo off
rem Double-click on the server. Removes earlier installs of the new gateway (sms-gateway.exe) so it can be installed clean.
rem It never stops any other program, including the 2012 gateway (XAMPP, php, gammu) or AVEVA Edge.
set "BAT=%~f0"
fltmc >nul 2>&1
if not errorlevel 1 goto elevated
powershell -NoProfile -Command "Start-Process -FilePath $env:BAT -Verb RunAs"
exit /b
:elevated
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = Get-Content -Raw -LiteralPath $env:BAT; Invoke-Expression ($s -split '(?m)^::POWERSHELL\r?$')[1]"
echo.
pause
exit /b
::POWERSHELL
$dir = "C:\SMSGateway"
$port = 8000
try { Start-Transcript -Path (Join-Path (Split-Path $env:BAT) "remove-log.txt") -Append | Out-Null } catch {}

Write-Host "`n=== 1. Startup task ==="
$tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
    $_.TaskName -eq "SMS Gateway" -or ($_.Actions | Where-Object { $_.Execute -match 'sms-gateway\.exe' })
})
foreach ($t in $tasks) {
    Stop-ScheduledTask -TaskName $t.TaskName -TaskPath $t.TaskPath -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $t.TaskName -TaskPath $t.TaskPath -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed task: $($t.TaskName)"
}
if (-not $tasks) { Write-Host "None found." }

Write-Host "`n=== 2. Running sms-gateway.exe ==="
$running = @(Get-Process -Name "sms-gateway" -ErrorAction SilentlyContinue)
foreach ($p in $running) {
    Write-Host "Stopping PID $($p.Id)  $($p.Path)"
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
}
if (-not $running) { Write-Host "None running." }
Start-Sleep 3

Write-Host "`n=== 3. Firewall rule and shortcuts ==="
Get-NetFirewallRule -DisplayName "SMS Gateway" -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
Remove-Item "$env:PUBLIC\Desktop\SMS Gateway.lnk" -Force -ErrorAction SilentlyContinue
Remove-Item "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\SMS Gateway" -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "Done."

Write-Host "`n=== 4. Folder $dir ==="
if (Test-Path $dir) {
    $files = @(Get-ChildItem $dir -Force)
    if ($files) {
        $files | ForEach-Object { Write-Host "  $($_.Name)" }
        Write-Host "This holds the old database (contacts, SMS history) and settings."
        if ((Read-Host "Type DELETE to erase them, or press Enter to keep them") -ceq "DELETE") {
            Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path $dir) { Write-Host "Couldn't delete all of it. Close anything using it and run this again." }
            else { Write-Host "Deleted." }
        } else { Write-Host "Kept." }
    } else {
        Remove-Item $dir -Force -ErrorAction SilentlyContinue
        Write-Host "It was empty. Removed."
    }
} else { Write-Host "Already gone." }

Write-Host "`n=== 5. Port $port ==="
$owners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
if (-not $owners) {
    Write-Host "Port $port is free."
    Write-Host "`nREADY. Now double-click sms-gateway.exe and answer Yes."
} else {
    foreach ($id in $owners) {
        $o = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
        Write-Host "Port $port is used by PID $id : $($o.Name)"
        Write-Host "  Path: $($o.ExecutablePath)"
        Write-Host "  Command: $($o.CommandLine)"
        if ("$($o.Name) $($o.ExecutablePath)" -match 'xampp|httpd|apache') {
            Write-Host "  This looks like XAMPP, part of the 2012 SMS gateway. It may still be sending your real SMS."
        }
    }
    Write-Host "This isn't the new gateway, so it was NOT stopped."

    $free = 8001..8010 | Where-Object { -not (Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue) } | Select-Object -First 1
    if (-not $free) {
        Write-Host "`nNOT READY. Ports 8001-8010 are also in use. Send remove-log.txt to your developer."
    } elseif ((Read-Host "`nInstall the new gateway on port $free instead? Y or N") -match '^[Yy]') {
        New-Item -ItemType Directory -Force $dir | Out-Null
        $cfg = Join-Path $dir "config.json"
        $c = if (Test-Path $cfg) { Get-Content -Raw $cfg | ConvertFrom-Json } else { [pscustomobject]@{} }
        $c | Add-Member -NotePropertyName web_port -NotePropertyValue $free -Force
        [IO.File]::WriteAllText($cfg, ($c | ConvertTo-Json -Depth 5))
        Write-Host "`nREADY. Now double-click sms-gateway.exe and answer Yes."
        Write-Host "The console will be at http://localhost:$free"
    } else {
        Write-Host "`nNOT READY. The new gateway can't install until port $port is free or it uses another port."
    }
}
Write-Host ""
try { Stop-Transcript | Out-Null } catch {}

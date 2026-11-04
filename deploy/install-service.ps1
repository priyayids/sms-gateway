# Run as Administrator from the folder holding sms-gateway.exe:
#   powershell -ExecutionPolicy Bypass -File install-service.ps1
# Starts the gateway at boot (as SYSTEM, no login needed), restarts it if it stops, opens the web port.
$ErrorActionPreference = "Stop"
$exe = Join-Path $PSScriptRoot "sms-gateway.exe"
if (-not (Test-Path $exe)) { throw "sms-gateway.exe not found next to this script" }
$port = 8000
$cfg = Join-Path $PSScriptRoot "config.json"
if (Test-Path $cfg) { $c = Get-Content $cfg -Raw | ConvertFrom-Json; if ($c.web_port) { $port = $c.web_port } }

$action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtStartup
# ExecutionTimeLimit 0 = never kill it (the default stops tasks after 3 days)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName "SMS Gateway" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null

Get-NetFirewallRule -DisplayName "SMS Gateway" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "SMS Gateway" -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow | Out-Null

Start-ScheduledTask -TaskName "SMS Gateway"
Write-Host "Installed. Open http://localhost:$port and sign in. Logs: $PSScriptRoot\logs\gateway.log"

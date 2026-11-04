# Run as Administrator: stops the gateway and removes the startup task and firewall rule. Keeps config.json, smsgw.db and logs.
Stop-ScheduledTask -TaskName "SMS Gateway" -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "SMS Gateway" -Confirm:$false -ErrorAction SilentlyContinue
Get-NetFirewallRule -DisplayName "SMS Gateway" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Get-Process sms-gateway -ErrorAction SilentlyContinue | Stop-Process -Force
Write-Host "Removed."

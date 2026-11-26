# DJP go-live

Target: the DJP production server (`192.168.55.20`, user `mini pc`). MConex and its project already run there as a separate service. **This deploy doesn't install or change them:** the gateway only reads the alarm log and the alarm list.

The install steps are in [gateway/README.md](../gateway/README.md#install-on-windows-production). This page adds what is specific to DJP. Budget about 2 hours, plus waiting for a real alarm.

## Status on 5 Nov 2026

| Item | Result |
|---|---|
| Automated tests | 94 pass |
| Packaged app on Linux: fresh database, Sync from the real project folder, real-format alarm line | Passed |
| Flood under load, abrupt kill, backup and restore (packaged app, Linux) | Passed |
| Real SMS through SQLite | **Not reliable yet.** The router accepted #10 and #11 at 14:22, on the last retry, about 19 minutes late. Test SMS #12 at 15:44 timed out on all 6 attempts and is `failed`, while the modem showed `Registered` on 4G with RSRP about -118. None of its attempts reached the phone. A direct send at 17:30 got no answer in 120 s, while login and modem status answered in under a second (RSRP -116, RSRQ -17, SINR 0). A USSD credit check also got no answer in 90 s, while the modem answered an AT query in 0.3 s. So the hang is in what needs a reply from the mobile network, and a longer timeout won't fix it. **Resolve this first:** see section 2 |
| Exe built under Wine on Linux, now windowless with the one-click installer built in | Built. Under Wine, started by Windows with no terminal, it ran the console and reports and turned a real-format alarm line into an incident. The shortcut's open step worked. Wine has no Scheduled Task or firewall commands, so the install itself can't be tested there |
| **One-click install on real Windows: Scheduled Task, firewall, folder permissions, shortcuts** | **Not yet run. First check: double-click the exe. The console must open, then the desktop shortcut must open it again with no permission prompt. Then reboot and confirm it comes back** |

## 1. Prepare

1. Get `sms-gateway.exe` version 2026-11-26: [deploy/2026-11-26](../deploy/2026-11-26) or the [v2026-11-26 release](https://github.com/priyayids/sms-gateway/releases/tag/v2026-11-26). Other ways: [README Step 1](../gateway/README.md#step-1-get-the-exe). Also bring the previous exe from [deploy/2026-11-09](../deploy/2026-11-09), in case you need to roll back.
2. Get the list of people, phone numbers and which alarms each one should receive.

## 2. Check on the server

| Check | How | If it fails |
|---|---|---|
| **The server can reach the RUT240.** Today the router is cabled to the Linux dev PC (`192.168.1.1`), and the server is on Wi-Fi `192.168.55.x`, a different network | Open `https://192.168.1.1` in a browser on the server: the router's login page appears | Connect the RUT240 LAN port to the server (cable, second NIC or USB-Ethernet), to a switch on the same network, or use the RUT240's Wi-Fi. Use the address the server can reach in the router settings |
| **Router signal at its final position.** RSRP was about -120 dBm on 4 Nov. The modem dropped to 2G and to `Searching`, and SMS sends timed out | Overview → SIM & network, after section 3 | Check the antennas and move it near a window. Aim for `Registered` on 4G with RSRP around -100 or better, then send a *Test SMS* and confirm it arrives **once and within seconds**. Don't go live until it does. If it times out but arrives anyway, the 15 s send timeout is too short and retries will send duplicates; if it never arrives, the problem is the modem, signal or SIM |
| SIM has credit | **Settings → SIM credit → Check credit**, or the SIM in a phone: dial `*888#` | Top up |
| Windows date, time and time zone (UTC+7) | Windows clock and **Date & time** settings | Fix it: the alarm file name is the date |
| The alarm log exists | File Explorer: `C:\Users\mini pc\Documents\Aveva Edge 2020 Projects\DJP\Alarm` has `alYYMMDD.alh` | Ask whoever runs MConex to enable alarm history |
| **The server powers on by itself after a power cut** | BIOS: *Restore on AC power loss* is **Power On** | Set it. The gateway can't recover if the PC stays off |
| **MConex starts by itself after a reboot** | Reboot without logging in, then check that today's `alYYMMDD.alh` keeps growing | Ask whoever runs MConex. Without it, no alarms reach the gateway. This check needs care on production: agree a time first |
| **Is port 8001 free?** The gateway uses 8001 by default, because the 2012 gateway's XAMPP uses 8000 | Run `gateway/packaging/remove-old-sms-gateway.bat` on the server: it clears earlier installs of the new gateway, names the port's owner, never stops other programs, and can set a free port such as 8001 | Keep XAMPP running until section 4. The new gateway can stay on the other port after cut-over |
| **Is the old 2012 gateway running?** | Task Manager: `php.exe`, `gammu*`. Startup folders (`shell:startup`, `shell:common startup`): `send_sms_start.bat`, `escalate_repeat sms_start.bat`, `run_gammu_service.bat` | Leave it running until section 4, then switch it off |

## 3. Install

Follow Steps 1 to 4 in the [README](../gateway/README.md#install-on-windows-production). For DJP:

- **Step 3, Settings:** press **Browse** and pick `C:\Users\mini pc\Documents\Aveva Edge 2020 Projects\DJP`, then enter the router address from section 2.
- **Step 3, alarms:** Sync loads 553 alarms.
- **Step 4:** use rT2 · T2 Hi for the real test alarm. Moving T2 straight from HI to LO sends Normalise, then LO about 11 seconds later, because MConex logs them as two alarms.

## 4. Cut over from the old gateway

Only after Step 4 passes:
1. Stop the old gateway: end `php.exe` and gammu processes, and move the old startup shortcuts (section 2) to `C:\SMSGateway\legacy-startup-backup\`. Don't delete them: that's the rollback.
2. Reboot once more and confirm only the new gateway sends: one SMS per alarm, not two.

## Go-live checklist

- [ ] Overview: Operational (feed, router, SIM all green)
- [ ] Test SMS arrives once, within seconds
- [ ] Admin password changed
- [ ] A real alarm produced exactly one SMS per recipient
- [ ] Survives a reboot without logging in: console opens from another PC, Overview is Operational, MConex is running
- [ ] Old gateway's startup shortcuts moved away
- [ ] Every important alarm has a group (*Alarm groups*, filter); everything else shows as *unrouted*
- [ ] Any test contacts and groups removed
- [ ] First backup taken (README → Database)

## Rollback

**To the previous version (2026-11-09, DJP design):** double-click the old `sms-gateway.exe` and answer **Yes**. It installs over the new one; data and settings stay: 2026-11-26 only added database columns that 2026-11-09 ignores. 2026-11-09 defaults to port 8000, so set `web_port` in `config.json` first if XAMPP holds 8000. Press Ctrl+F5 in the browser. Steps: `INSTALL.txt` → *ROLL BACK TO THE PREVIOUS VERSION*.

**To the old 2012 gateway:** Start Menu → **SMS Gateway → Uninstall SMS Gateway**. This stops it and removes the startup task, firewall rule and shortcuts. Move the old startup shortcuts back from `legacy-startup-backup\` and reboot. The old gateway is back as it was.

## Fallback: run from source (if the exe build fails)

This needs uv, and internet for the first `uv sync`, on the machine running it.
```powershell
cd C:\path\to\gateway
uv sync
$env:SMSGW_HOME = "C:\SMSGateway"     # smsgw.db, config.json and logs go there
uv run python run.py
```
To start it at boot this way, create the Scheduled Task by hand with action `"%USERPROFILE%\.local\bin\uv.exe" run python run.py`,
start-in folder = the `gateway` folder, environment `SMSGW_HOME=C:\SMSGateway`, run as the `mini pc` user ("run whether user is logged on or not").

## Troubleshooting

See [Troubleshooting in the README](../gateway/README.md#troubleshooting).

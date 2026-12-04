# SMS Gateway

Full reference (architecture, ERD, routes, logs): [../docs/PROJECT.md](../docs/PROJECT.md) · Deploy: [../docs/DEPLOY-WINDOWS.md](../docs/DEPLOY-WINDOWS.md)

Sends an SMS through a Teltonika RUT240 when an MConex alarm is raised and when it returns to normal. It is one-way: nobody replies or acknowledges in the gateway.
One program (FastAPI + background threads, shipped as `sms-gateway.exe` for Windows) with a built-in SQLite database. There's no database to install.

## Install on Windows (production)

The gateway runs on the same Windows server as MConex, and needs no internet there. MConex and its project must already be running: this guide doesn't set them up, and the gateway only reads their files.

```
MConex ──writes──► Alarm\alYYMMDD.alh ──read every 1 s──► sms-gateway.exe ──HTTPS──► RUT240 + SIM ──SMS──► phones
                                                                     │
                                                         smsgw.db + config.json
```

### What you need

| Component | Where | Notes |
|---|---|---|
| MConex, already running with alarm history on | Server | Writes `<project>\Alarm\alYYMMDD.alh`. Separate service, not installed here |
| Teltonika RUT240, RutOS 7, with an active SIM | Reachable from the server over HTTPS | You need its address, a user and password, and a good signal |
| 64-bit Windows, 10 or Server 2016 or newer | Server | Set the correct date and time zone: alarm file names use the date |

Not needed on the server: Python, uv, Docker, IIS, a database server or internet.

### Step 1: Get the exe

Everything for the server is `sms-gateway.exe` plus a short guide, `INSTALL.txt`. Each version has its own folder in [`deploy`](../deploy): the current one is [`deploy/2026-11-29`](../deploy/2026-11-29); [`deploy/2026-11-26`](../deploy/2026-11-26) (user feedback round) is the previous version, kept to roll back.

The exe (about 32 MB) isn't stored in git, so get it one of these ways:
- **GitHub release:** download `sms-gateway.exe` from the [v2026-11-26 release](https://github.com/priyayids/sms-gateway/releases/tag/v2026-11-26).
- **GitHub:** on the repository's Actions page, run **Build Windows deploy folder** and download `sms-gateway-deploy`. This needs no Windows PC.
- **A Windows PC with internet and uv:** run `gateway\packaging\build.bat`.
- **Linux with Docker:** run `gateway/packaging/wine/build-exe.sh <commit> deploy/<date>` from the repository root. It builds under Wine, so test the exe on real Windows.

### Step 2: Install

Copy `sms-gateway.exe` to the server, double-click it and answer **Yes** when Windows asks for permission. If Windows says *Windows protected your PC*, press **More info**, then **Run anyway**. The exe isn't code-signed. If Windows Defender quarantines it, allow it or add an exclusion for `C:\SMSGateway`. The exclusion also stops antivirus from locking the database file.

In about a minute your browser opens the console. The install did this:
- copied the program to `C:\SMSGateway`
- made that folder readable only by Administrators and SYSTEM, because `config.json` holds passwords and `smsgw.db` holds phone numbers. Normal users can only run the exe
- created a Scheduled Task named **SMS Gateway** that starts at boot with no login. The task keeps a small supervisor running, which restarts the server about 15 seconds after any crash and logs it
- opened the web port in the firewall
- added an **SMS Gateway** shortcut on the desktop, and **Stop** and **Uninstall** in the Start Menu

The exe you copied can be deleted afterwards.

Two things the gateway can't do itself, so set them up on the server: **power-on after a power cut** (BIOS setting *Restore on AC power loss*), and **starting MConex at boot**. Without MConex there are no alarms to send, and **Overview can still show Operational**, because it can't tell "MConex is off" from "no alarms today".

### Step 3: Configure in the browser

Sign in at `http://localhost:8001` as **superadmin / superadmin123** (only the superadmin sees **Settings**; the operators' login is **admin / admin123**), then open **Settings**, fill these in and press **Save settings**:

| Section | Value |
|---|---|
| Project | Project name and time zone, e.g. `DJP`, `Asia/Jakarta` |
| MConex | Press **Browse** and pick the project folder, marked *MConex project*, or type the path, e.g. `C:\Users\mini pc\Documents\Aveva Edge 2020 Projects\DJP`. Browse shows the server's folders, even from another PC. Use a local path, not a mapped drive. The hints must turn green after saving |
| Teltonika router | Address, user and password. Modem ID is normally `1-1` |

Then:
1. Change both passwords: sign in as each user and click the user name at the bottom of the side menu (**Account**).
2. Add the people and groups in **Contacts**.
3. Press **Alarm groups → Sync from MConex project** to load the alarm list.
4. Tick who gets each alarm in **Alarm groups**. An alarm with no group is recorded but texts nobody.

### Step 4: Test

| Test | Expected |
|---|---|
| **Overview** | **Operational**, with the network `Registered` |
| **Settings → Test SMS** to your phone | Arrives within seconds |
| A real MConex alarm that has a group, then let it return to normal | Alarm SMS within about 5 seconds, then the back-to-normal SMS. **These go to the alarm's real recipients** |
| **Incidents** shows today's alarms from the MConex alarm file; Export Excel. Then on **Overview** open an active alarm and download its PDF report | All open |
| Reboot the server **without logging in**, then open `http://<server-ip>:8001` from another PC | The console works and Overview is Operational |

If an old SMS system is still running, switch it off only after these pass. Until then, a real alarm can send two SMS. For DJP, see the [runbook](../docs/DEPLOY-WINDOWS.md).

## Start, stop and update

| Action | How |
|---|---|
| Open or start | Double-click **SMS Gateway** on the desktop. If the gateway is stopped, it starts it first, and Windows asks for permission once |
| Stop | Start Menu → **SMS Gateway → Stop SMS Gateway** |
| Status | **Overview** in the console, or `http://localhost:8001/healthz` |
| Read the log | `C:\SMSGateway\logs\gateway.log`, in Notepad |
| Remove | Start Menu → **SMS Gateway → Uninstall SMS Gateway**. Keeps `config.json`, logs and the database |

**Update:** back up the database, then double-click the new `sms-gateway.exe` and answer **Yes**. It stops the old one, replaces it and starts it. `config.json` and the data stay. New tables are added at startup, but a release that changes existing tables needs its own upgrade step, so read its notes first.

**Changed the web port?** Double-click `sms-gateway.exe` again, so the shortcut and firewall rule use the new port.

## Files on the server

| File | What it is |
|---|---|
| `sms-gateway.exe` | The whole program |
| `smsgw.db` | **The database**, created at first start: contacts, alarm groups, incidents, SMS history and queue. Keep it private and back it up |
| `smsgw.db-wal`, `smsgw.db-shm` | SQLite's working files, next to the database. Normal to see. Never delete them while the database matters: they can hold recent data |
| `config.json` | All settings. Created at first start. Keep it private and back it up |
| `logs\gateway.log` | Events. Rotates at 5 MB and keeps 5 old files |

## Configuration

Use the **Settings** page where you can: it saves to `config.json` next to the exe and applies right away, except the web port. If you edit the file by hand, restart the gateway. Environment variables override the file.

Format (JSON). You only need the keys you want to change:
```json
{
  "site_name": "DJP",
  "site_tz": "Asia/Jakarta",
  "project_path": "C:\\Users\\mini pc\\Documents\\Aveva Edge 2020 Projects\\DJP",
  "alarm_dir": "",
  "alarm_start_at": "end",
  "rut_url": "https://192.168.1.1",
  "rut_user": "smsgw",
  "rut_password": "router-password",
  "rut_modem": "1-1",
  "rut_verify_tls": false,
  "alarm_sms": "{time} ({site})\n{message} > Alarm\nValue: {value}",
  "normal_sms": "{time} ({site})\n{message} > Normalise\nValue: {value}",
  "send_on_normal": true,
  "repeat_enabled": false,
  "repeat_interval_min": 10,
  "repeat_max": 3,
  "flood_threshold": 10,
  "web_port": 8001,
  "session_secret": "a-long-random-string"
}
```

Two format rules if you edit by hand:
- **Windows paths:** double every backslash (`C:\\Users\\…`).
- **SMS line breaks:** write `\n`.

| Key | Default | Meaning | On Settings page |
|---|---|---|---|
| `site_name` | `DJP` | Shown in the console and as `{site}` in SMS | Yes |
| `site_tz` | `Asia/Jakarta` | Time zone for SMS times, reports and date filters | Yes |
| `project_path` | empty | MConex project folder | Yes |
| `alarm_dir` | empty | Alarm log folder. Empty means `<project>\Alarm` | Yes |
| `alarm_start_at` | `end` | Very first start: `end` skips today's existing alarms, `beginning` texts them | Yes |
| `rut_url`, `rut_user`, `rut_password` | `https://192.168.1.1`, empty, empty | Router address and login | Yes |
| `rut_modem` | `1-1` | Modem ID | Yes |
| `rut_verify_tls` | `false` | Verify the router's certificate. It's self-signed, so leave this off and keep the link on a trusted network | Yes |
| `alarm_sms`, `normal_sms` | As in the example | SMS text. Placeholders: `{time} {site} {tag} {message} {value} {id}` | Yes |
| `send_on_normal` | `true` | Send an SMS when an alarm returns to normal | Yes |
| `repeat_enabled` | `false` | Resend the alarm SMS while it stays active | Yes |
| `repeat_interval_min` | `10` | Minutes between repeats, 1 to 30 | Yes |
| `repeat_max` | `3` | Repeats per alarm, 1 to 20 | Yes |
| `web_port` | `8001` | Console port. Double-click `sms-gateway.exe` again to apply it to the gateway, shortcut and firewall rule | Yes |
| `flood_threshold` | `10` | More new alarms than this at once sends one summary per person | File only |
| `web_host` | `0.0.0.0` | Network address the console listens on | File only |
| `session_secret` | Generated on first start | Signs console logins. Changing it signs everyone out | File only |
| `balance_ussd` | `*888#` | USSD code behind **Settings → SIM credit**. `*888#` is Telkomsel; change it for another operator | File only |
| `watch_interval_s`, `tick_interval_s`, `send_interval_s`, `max_send_attempts` | `1`, `10`, `5`, `6` | Fine tuning. Rarely needed | File only |

## Database: query and backup

The database is one SQLite file built into the program, `C:\SMSGateway\smsgw.db`. There's no service, port or password.

### Back up

There's no automatic backup yet. Stop the gateway so the copy is consistent, copy every `smsgw.db*` file along with `config.json`, then start it again. It takes seconds. Alarms written during the stop are picked up from the alarm log on restart.

1. Stop the gateway: Start Menu → **SMS Gateway → Stop SMS Gateway**.
2. In File Explorer, open `C:\SMSGateway`. If Windows says you don't have permission, press **Continue**.
3. Copy every `smsgw.db*` file and `config.json` to another disk or PC.
4. Double-click **SMS Gateway** on the desktop to start it again.

### Restore

Stop the gateway first. Delete the current `smsgw.db*` files, because old working files must not be mixed with a restored database. Then copy the backup's files back to `C:\SMSGateway\` and start it.

### Query

Use [DB Browser for SQLite](https://sqlitebrowser.org/) (the portable version needs no install). **Open a copy from a backup, not the live file.** A tool holding the live file open can make the gateway wait or fail to save alarms.

Only read data this way. To change it, use the console.

Times are stored in **UTC**, so add your time zone offset to read them:
```sql
-- Alarms still open, in WIB (UTC+7)
SELECT tag, message, state, datetime(raised_at, '+7 hours') AS raised
FROM incidents WHERE state = 'open' ORDER BY raised_at DESC;

-- Alarms per day
SELECT date(raised_at, '+7 hours') AS day, count(*) FROM incidents GROUP BY day;

-- SMS by status
SELECT status, count(*) FROM messages GROUP BY status;
```
Tables are described in [PROJECT.md](../docs/PROJECT.md#4-data-model).

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Console doesn't open at all | Read the end of `logs\gateway.log`. `file is not a database`: `smsgw.db` is damaged, so restore a backup. Port in use: the installer names the port, so close the other program or change `web_port` |
| `database is locked` in the log | Another program has `smsgw.db` open, such as DB Browser or antivirus. Close it, and work on a copy |
| **Alarm folder not reachable** | Wrong project folder, or a mapped drive. Use a local path |
| Alarm feed is fine but no incidents | MConex has written no alarm today, or the alarm has no group (see **Alarm groups → Summary**, *No group*) |
| Message `failed` | Read the error on **Messages**. `Router not reachable`: network. `login failed`: router user or password |
| `/healthz` returns 503 and Overview says `Searching` | The modem isn't registered, so SMS can't go out. Check the antennas and router position, then try the SIM in a phone |
| SMS late, or stuck on `queued` with `The read operation timed out` | The router didn't answer within 15 s, usually a weak signal. The gateway retries after 30 s, 1, 2, 5 and 10 min, then marks it `failed`. Check the antennas and position |
| The same SMS arrives twice | A send can time out on the gateway's side and still go out from the router, and then the retry sends it again. Fix the signal first |
| **Check credit** times out | Same cause as SMS timeouts: the router isn't getting an answer from the mobile network. Check the signal, then try the SIM in a phone and dial the code there |
| SMS `sent` but not received | The router accepted it. Check the SIM's credit and the phone number |
| Can't open the console from another PC | Double-click `sms-gateway.exe` again to recreate the firewall rule |
| Forgot the admin password | Stop the gateway. Open the **live** `smsgw.db` in DB Browser, run `DELETE FROM users;`, press **Write Changes** and close it. Start the gateway: `admin / admin123` and `superadmin / superadmin123` are created again. Forgot only the superadmin password: run `DELETE FROM users WHERE role = 'superadmin';` instead |

## Develop (Linux or Windows)

```bash
cd gateway
cp .env.example .env              # optional: everything can be set on the Settings page (writes config.json)
uv sync
uv run python run.py              # http://localhost:8001
# creates smsgw.db here; first sign-in: superadmin / superadmin123 (Settings) or admin / admin123; change them under Account
uv run python -m app.cli router-status
```
Settings priority: environment variables > `config.json` (Settings page) > `.env`. Tables are created at startup.
Tests use a temporary database, so they need no setup and never touch `smsgw.db`.

## How alarms reach the router

```
MConex writes <project>\Alarm\alYYMMDD.alh ──(watcher reads new lines every 1 s)──► engine: incident + one queued SMS per phone
   ──(sender, every 5 s)──► RUT240 REST API over HTTPS: POST /api/login → bearer token,
                            POST /api/messages/actions/send {"data": {"number", "message", "modem": "1-1"}}
   ──► SIM ──► operator's phone
```
Contacts and groups never go to the router: they live in `smsgw.db`. The gateway sends the router one request per phone number.
Health: `GET /api/modems/status` once a minute.

## Operate

| Need | Where |
|---|---|
| Is it working? | Overview page, or `GET /healthz` (200 = OK, 503 = alarm folder, watcher, router or mobile network problem) |
| Why didn't someone get an SMS? | Messages page: status, attempts, router error. Failed messages can be retried |
| Received SMS | **Messages → Inbox**: live from the router's SIM. Delete one message or all of them, after a confirmation; it can't be undone |
| SIM credit | **Settings → SIM credit → Check credit**, or put the SIM in a phone and dial `*888#` (Telkomsel) |
| Reports | **Incidents** and **Messages** (every tab, Inbox too): filter, then *Export Excel*. Each incident's detail page (from Overview or Messages) has a *PDF report* |
| Old SMS log (2012 gateway) | **Settings → Import old SMS log**: upload the `sentitems.sql` export (unpack a `.rar` first). The SMS appear in **Messages** marked *old system*; filter a month to see its total |
| Logs | `logs\gateway.log` next to the exe |

## Test

Raise a real alarm in MConex, or write fake alarm lines into the alarm folder (same format MConex uses; needs a writable folder, so not the read-only share):
```bash
uv run python -m app.cli simulate rT2 "T2 Hi Alarm DC lama"          # raise
uv run python -m app.cli simulate rT2 "T2 Hi Alarm DC lama" normal   # back to normal
```

```bash
uv run pytest -q     # uses a temporary database and docs/samples/*.alh
```

## Code map

| File | Does |
|---|---|
| `app/alarm_file.py` | Detect UTF-16/UTF-8, parse the 28-field lines, read only new complete lines |
| `app/engine.py` | Alarm → incident → queued SMS; flood summary; repeat tick |
| `app/workers.py` | Watcher / tick / sender loops (threads), retry with backoff, health info |
| `app/rut240.py` | Router REST client (login token, send, modem status) |
| `app/web.py` + `templates/` | Admin pages, `/healthz` |
| `app/alarm_history.py` | Incidents page: compiles the `.alh` files into one row per alarm |
| `app/reports.py` | Incidents Excel export, incident PDF report |
| `app/db.py`, `app/models.py` | SQLite connection and locking; tables |
| `app/cli.py` | `init-db`, `create-user`, `router-status`, `simulate` |
| `app/mconex_project.py` | Read alarm definitions from `<project>/Database/tagl.txt` (Alarm groups → Sync) |
| `app/settings.py` | Settings from env / `config.json` / `.env`; `save()` used by the Settings page |
| `run.py`, `packaging/` | Entry point, PyInstaller spec, `build.bat`, Windows smoke test |
| `../deploy/<date>/` | What goes to the server, one folder per version: exe (not in git), `INSTALL.txt` |

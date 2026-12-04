# SMS Alarm Gateway — Project Reference

Current state, 2026-11-04. This is the reference for **how the system works today**.
Installing: [gateway/README.md](../gateway/README.md). DJP go-live: [DEPLOY-WINDOWS.md](DEPLOY-WINDOWS.md).

---

## 1. What it does

When MConex raises an alarm, the gateway sends an SMS to the right people through a **Teltonika RUT240** router.
It is **one-way**: nobody replies to the SMS or acknowledges in the gateway. *Messages → Inbox* shows what the SIM received and can delete it, but that text is never processed. If switched on in Settings, the gateway repeats the SMS while the alarm stays active.
When the alarm clears, it sends a "back to normal" SMS and closes the incident.

It replaces the 2012 gateway (PHP + MySQL + gammu + `.bat` loops).

| Term | Meaning |
|---|---|
| **Alarm** | One MConex alarm definition: a **tag** (`rT2`) plus a **message** (`T2 Hi Alarm DC lama`). One tag can have several alarms (Hi, Lo, …) |
| **Rule** | Gateway setting for an alarm: which **groups** get it. The *Alarm groups* page edits the groups of many rules at once |
| **Incident** | One occurrence of an alarm, from raise to back-to-normal |
| **Unrouted** | An alarm occurrence with no rule that has recipients. Recorded, nobody texted |
| **Group / Contact** | People (mobile numbers) organised in named groups. A contact can be in several groups |

---

## 2. Architecture

```mermaid
flowchart LR
    subgraph WIN["Windows PC (MConex PC)"]
        AV["MConex runtime"] -->|writes| ALH[("Project\\Alarm\\alYYMMDD.alh")]
        TAGL[("Project\\Database\\tagl.txt")]
        subgraph GW["sms-gateway.exe (one process)"]
            WEB["Web console + API<br/>FastAPI / uvicorn :8001"]
            W["Watcher<br/>every 1 s"]
            T["Scheduler tick<br/>every 10 s"]
            S["Sender<br/>woken on queue, else every 5 s"]
            E["Engine<br/>(incident state machine)"]
        end
        CFG[("config.json")]
        DB[("smsgw.db<br/>SQLite file")]
        LOG[("logs\\gateway.log")]
    end
    R["RUT240 router + SIM<br/>RutOS 7 REST API"]
    P(("Operators' phones"))

    ALH --> W --> E
    T --> E
    TAGL -->|"Sync from project"| WEB
    E --> DB
    WEB <--> DB
    S <--> DB
    S -->|"HTTPS: login + send SMS"| R
    R -. SMS .-> P
    GW --- CFG
    GW --- LOG
```

- **One process.** The web console and three background threads (watcher, tick, sender) run inside the same program. No message broker, no Redis.
- **The database is one file, and it's also the queue.** SQLite is built into the program, with no service to run. Every SMS is first a row in `messages` (`queued`), then sent by the sender thread. A crash or restart loses nothing.
- **Every state change is one database transaction**, so an alarm line is never texted twice, even across restarts.
- **Browser UI is server-rendered** (Jinja2 templates + one CSS file + ~30 lines of JavaScript for live refresh and tick-all-column). No frontend build step.

| Component | Tech | File |
|---|---|---|
| Web server | FastAPI on uvicorn | `app/main.py`, `run.py` |
| Pages and API | Jinja2 templates, HTML forms | `app/web.py`, `app/templates/` |
| Reports | openpyxl (Excel), reportlab (PDF) | `app/reports.py` |
| Alarm file reader | Python, BOM-based UTF-16/UTF-8 detection | `app/alarm_file.py` |
| MConex project reader | parses `tagl.txt` | `app/mconex_project.py` |
| Engine | incident state machine, routing, SMS text | `app/engine.py` |
| Background loops | threads | `app/workers.py` |
| Router client | httpx (REST, bearer token) | `app/rut240.py` |
| Database | SQLite (`smsgw.db`, WAL mode) via SQLAlchemy 2 | `app/db.py`, `app/models.py` |
| Settings | pydantic-settings, `config.json` | `app/settings.py` |
| Packaging | PyInstaller one-file `.exe` that installs itself: Scheduled Task with a restart supervisor, firewall rule, shortcuts | `run.py`, `app/installer.py`, `packaging/` |

---

## 3. Technical flows

### 3.1 Alarm raised → SMS

```mermaid
sequenceDiagram
    autonumber
    participant AV as MConex (.alh file)
    participant W as Watcher (1 s)
    participant E as Engine
    participant DB as SQLite
    participant S as Sender
    participant R as RUT240
    participant P as Phone
    AV->>W: new line appended (active=1, ack_pending=1)
    W->>W: read only bytes after saved offset, parse complete lines
    W->>E: AlarmEvent(tag, message, value, raised_at)
    E->>DB: incident (tag, message, raised_at) already exists? → stop (dedup)
    E->>DB: find rule: exact message beats tag-wide; rules without groups ignored
    alt rule found
        E->>DB: INSERT incident state=open
        E->>DB: INSERT messages (one per phone of the rule's groups) status=queued
    else no rule
        E->>DB: INSERT incident state=unrouted (nobody texted)
    end
    W->>DB: save new file offset — same transaction as above
    W-->>S: wake
    S->>DB: SELECT queued, then end the transaction before calling the router
    S->>R: POST /api/login → token (cached ~5 min)
    S->>R: POST /api/messages/actions/send {number, message, modem}
    alt router OK
        S->>DB: status=sent, sent_at
        R-->>P: SMS
    else router error
        S->>DB: attempts+1, retry after 30 s, 1 m, 2 m, 5 m, 10 m → failed after 6
    end
```

Default SMS text (editable in *Settings → Alerts*; placeholders `{time} {site} {tag} {message} {value} {id}`):
```
04/11/2026 14:05 (DJP)
T2 Hi Alarm DC lama > Alarm
Value: 28
```

The `{time}` in an SMS comes from the alarm log, not the gateway clock: the raise time for alarm and repeat SMS, the normalize time for back-to-normal SMS (the clock is used only if that field is blank), and the earliest raise time for a flood summary.

### 3.2 Back to normal

MConex writes a line with `active=0`. If *Send SMS when an alarm returns to normal* is on, the same groups get the back-to-normal SMS (with the value **at normalization**).
The incident becomes `closed`. Only this closes an incident. MConex acknowledge lines (`ack_pending=0`) are read and ignored.

### 3.3 Repeat (scheduler tick, every 10 s)

```mermaid
stateDiagram-v2
    [*] --> open: alarm line, rule with recipients
    [*] --> unrouted: alarm line, no rule
    open --> open: tick — repeat due → resend to rule groups
    open --> closed: back to normal
    unrouted --> closed: back to normal
    closed --> [*]
```

- One switch in *Settings → Alerts*, **off by default**: every 1–30 minutes (`repeat_interval_min`), at most 1–20 times per alarm (`repeat_max`).
- An alarm stops repeating when it returns to normal, reaches the maximum, or the switch is turned off.
- It applies to alarms raised after the switch is turned on, so turning it on doesn't text every old open alarm at once.
- Each incident has `next_action_at`; the tick picks incidents with `state='open' AND next_action_at <= now()`.
- If more than `flood_threshold` alarms are due in one tick, each person gets one summary instead.

### 3.4 Flood guard

When MConex starts it logs every active alarm at once (seen: 313 lines in one second). If one read brings more than `flood_threshold` (default 10) new incidents,
each person gets **one summary SMS** (`25 alarms raised: T2 Hi …; H6 Hi …`) instead of 25 SMS. Its time is the earliest raise time in the summary. The incidents are still tracked normally.

### 3.5 Reading the alarm file safely

- MConex writes one file per day: `alYYMMDD.alh`. The watcher reads today's file and finishes yesterday's after midnight.
- It stores `(file name, byte offset)` in `file_offsets` and reads only new, **complete** lines.
- Encoding is detected by the BOM: Windows writes UTF-16 LE, IoT View writes UTF-8.
- **First start:** begins at the end of today's file (`alarm_start_at = end`), so old history isn't texted.

### 3.5.1 Alarm file fields

Verified on real DJP files (`docs/samples/`): format `005`, **28 fields**, `|`-separated. The first line is `Alarm Summary`. Each state change appends a **new line** that repeats the original raise date and time. MConex publishes no spec; the meanings of fields 9 to 12 were matched against `Database/tagl.txt`. Fields 8, 18 and 23 never vary in the samples, so their meaning is unconfirmed.

| # | Meaning | Example | Gateway use |
|---|---|---|---|
| 0 | Format version (`004` in 2012, `005` in MConex 2020) | `005` | None |
| 1, 2 | Raise date `dd/mm/yyyy`, time `HH:MM:SS.mmm` | `29/10/2026`, `14:37:08.007` | `raised_at`, dedup key, SMS time |
| 3 | Tag name | `rT2` | Rule match, SMS |
| 4 | Alarm message | `T2 Hi Alarm DC lama` | Rule match, SMS |
| 5 | Ack pending (1 = not acknowledged, 0 = acknowledged) | `1` | Lines with `0` are ignored |
| 6 | **Active** (1 = in alarm, 0 = normalized) | `1` | Raise or back to normal |
| 7 | Tag value at this event | `25.000000` | SMS `{value}` |
| 9 | Priority | `0` | None |
| 10 | Selection label | `a` | None |
| 11 | Alarm type bits: 1 HiHi, 2 Hi, 4 Lo, 8 LoLo, 16 Rate, 32 Dev+, 64 Dev- | `2` | None |
| 12 | Alarm group number | `1` | None |
| 13, 14 | Normalize date, time (blank if active) | `29/10/2026`, `14:43:28.253` | `normalized_at`, SMS time |
| 15, 16 | Ack date, time | `29/10/2026`, `14:37:12.270` | None |
| 17, 19 | User, user full name | `support` | None |
| 20 | Computer | `DESKTOP-HM33682` | None |
| 21 | Tag value when the alarm started | `28.000000` | None |
| 22 | UTC offset of the times, in minutes, sign inverted | `-420` (UTC+7) | Time conversion |
| 24 | Internal alarm id `tag#:0:0:type` | `49:0:0:2` | None |
| 25 to 27 | Blank or trailing fields | | None |

### 3.6 Sync alarm list from the MConex project

*Alarm groups → Sync from MConex project* reads `<project>\Database\tagl.txt` (553 alarms for DJP) and compares by `(tag, message)`:

| Case | Action |
|---|---|
| Only in project | new rule, no groups |
| In both | **groups untouched**; description updated from the project |
| Same tag and alarm type (Hi, Lo, …), message reworded | **same rule**: message updated, groups untouched. Rules remember the type (`alarm_type`) from their first sync |
| Only in gateway | kept, `in_project=false`, shown as *not in project*; deleted only via *Delete them* |

### 3.7 Live console

Overview, Incident detail and Messages call `GET /api/changes` every 2 s (paused when the tab is hidden).
It returns a fingerprint of message/incident counts and health. When it changes, the page re-fetches itself and swaps the content. No full reload.

### 3.8 Startup and first run

```mermaid
flowchart TD
    A[sms-gateway.exe starts] --> B[read config.json / env]
    B --> C{secrets still default?}
    C -- yes --> C1[generate random session secret, save] --> E
    C -- no --> E[open or create smsgw.db,<br/>create missing tables]
    E -- file damaged --> X[log the error and exit:<br/>the supervisor restarts it]
    E --> F{any user?}
    F -- no --> F1[create admin / admin123<br/>and superadmin / superadmin123]
    F -- yes --> G
    F1 --> G[start watcher, tick, sender threads]
    G --> H[console on :8001]
```

### 3.9 Reports

- **Incidents** is read straight from the `.alh` files (`app/alarm_history.py`), not from the database. Lines with the same tag, message and raise time are one alarm: one row with its active, normalized and acknowledged times (normalize and ack can come in either order; the ack may never come). Status: *Active*, *Active, acknowledged*, *Normal, not acknowledged*, *Normal, acknowledged*. From/To pick alarms by active day in the site's time zone (default today, at most 31 days); the file of the day after *To* is read too, so an alarm that cleared after midnight is complete. Tag, message, active and normalized time are sortable; sorted by tag, rows fold into one block per tag.
- **Incidents → Export Excel** (`.xlsx`): every row matching the status tab, dates and sort, not just the page. Columns: No., tag, alarm message, type, status, active, normalized and acknowledged time.
- **Incident detail → PDF report**: the incident's details and SMS history.

---

## 4. Data model

### 4.1 ERD

```mermaid
erDiagram
    contacts ||--o{ group_members : "is in"
    groups ||--o{ group_members : "has"
    rules ||--o{ rule_groups : "notifies"
    groups ||--o{ rule_groups : "notified by"
    rules |o--o{ incidents : "matched"
    incidents |o--o{ messages : "produced"

    contacts {
        int id PK
        varchar name
        varchar phone UK "E.164, +62…"
        bool active "false = paused"
    }
    groups {
        int id PK
        varchar name UK
        varchar description
    }
    group_members {
        int group_id PK,FK
        int contact_id PK,FK
    }
    rules {
        int id PK
        varchar tag "indexed"
        varchar message "NULL = any message of tag"
        varchar description
        bool enabled
        bool in_project "set by Sync"
    }
    rule_groups {
        int rule_id PK,FK
        int group_id PK,FK
    }
    incidents {
        int id PK
        int rule_id FK "NULL = unrouted"
        varchar tag
        varchar message
        varchar value "at raise"
        datetime raised_at
        varchar state "open|closed|unrouted"
        datetime normalized_at
        int repeats_sent
        datetime last_notified_at
        datetime next_action_at "indexed"
        datetime created_at
    }
    messages {
        int id PK
        int incident_id FK "NULL = test/summary"
        varchar phone
        text body
        varchar status "queued|sent|failed"
        int attempts
        datetime next_attempt_at
        text error
        datetime created_at
        datetime sent_at
    }
    file_offsets {
        varchar file_name PK "alYYMMDD.alh"
        int byte_offset
        datetime updated_at
    }
    users {
        int id PK
        varchar username UK
        varchar password_hash "argon2"
    }
```

`file_offsets` and `users` stand alone (no relations).

### 4.2 Tables in detail

**contacts**: people who receive SMS.

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer | PK | |
| name | varchar(100) | no | |
| phone | varchar(20) | no, **unique** | Stored E.164. `08…` and `62…` are converted to `+62…` on entry |
| active | boolean | no | `false` = paused: kept in groups but not texted |

**groups**: named lists of contacts. `name` unique (varchar 100), `description` varchar(255).

**group_members**: contact ↔ group (many-to-many). PK `(group_id, contact_id)`. Both FKs `ON DELETE CASCADE`.

**rules**: one per alarm (or per tag). Created by *Sync from MConex project*; groups are ticked in Alarm groups. Tag-wide rules (any message) made before 2026-11-26 still work but can no longer be created.

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer | PK | |
| tag | varchar(255) | no, indexed | MConex tag name, exact match |
| message | varchar(255) | yes | Exact alarm message. `NULL` = all messages of the tag. An exact-message rule beats a tag-wide rule |
| description | varchar(255) | no | From the MConex tag description on sync |
| enabled | boolean | no | Disabled rules are ignored |
| in_project | boolean | yes | Set by Sync: `true` in project, `false` removed from project, `NULL` never synced |

A rule with **no groups is ignored** when matching (alarm stays unrouted, and it doesn't hide a tag-wide rule).

**rule_groups**: rule ↔ group (many-to-many). PK `(rule_id, group_id)`, both `ON DELETE CASCADE`.

**incidents**: one alarm occurrence.

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer | PK | |
| rule_id | int FK rules | yes | `ON DELETE SET NULL`. `NULL` = unrouted |
| tag, message | varchar(255) | no | Copied from the alarm line |
| value | varchar(50) | no | Value at raise, as MConex logs it (`28.000000`) |
| raised_at | datetime (UTC) | no | From the alarm line, converted using the offset in field 22 |
| state | varchar(10) | no, indexed | `open`, `closed`, `unrouted` |
| normalized_at | datetime (UTC) | yes | |
| repeats_sent | int | no | |
| last_notified_at | datetime (UTC) | yes | Base for the next repeat |
| next_action_at | datetime (UTC) | yes, indexed | When the tick must look again; `NULL` = nothing pending |
| created_at | datetime (UTC) | no | When the gateway opened it |

Unique `(tag, message, raised_at)`: the **dedup key**. Re-reading a line can't create a second incident.

**messages**: outbox. `legacy_id` (unique, nullable) marks SMS imported from the 2012 gateway.

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer | PK | |
| incident_id | int FK | yes | `ON DELETE SET NULL`. `NULL` for test SMS, flood summaries |
| phone | varchar(20) | no | |
| body | text | no | |
| status | varchar(10) | no, indexed | `queued → sent` or `failed` |
| attempts | int | no | Failed send attempts so far |
| next_attempt_at | datetime (UTC) | yes | Backoff schedule |
| error | text | yes | Last router error (shown on Messages page) |
| created_at / sent_at | datetime (UTC) | | |

**file_offsets**: watcher bookmark. `file_name` PK (`al261104.alh`), `byte_offset`, `updated_at`.

**users**: console accounts. `username` unique, `password_hash` argon2. `role` is `admin` or `superadmin`; only a superadmin opens Settings. A fresh database gets `admin / admin123` and `superadmin / superadmin123`; an older one without a superadmin gets that account at startup.

### 4.3 Schema management

Tables are created at startup (`create_all`), which only adds missing tables. *Shortcut:* add Alembic migrations before the next change to existing tables in production.

### 4.3.1 SQLite settings

SQLite needs a few things set explicitly, all in `app/db.py` and `app/models.py`:

| Setting | Why |
|---|---|
| `journal_mode = WAL` | Crash-safe, with fast commits. Creates `smsgw.db-wal` and `smsgw.db-shm` |
| `synchronous = FULL` | A committed `sent` status survives a power cut, so an SMS isn't sent twice |
| `foreign_keys = ON` | Off by default in SQLite. The cascade rules in 4.4 depend on it |
| `BEGIN IMMEDIATE` + 30 s wait | Threads take turns. Without it, a read followed by a write fails with `database is locked` if another thread wrote in between. So **never keep a transaction open over slow work**: the sender ends its transaction before calling the router |
| `UtcDateTime` column type | SQLite has no time zones and would silently drop them. All times are stored in UTC, and a time with no zone is refused |

### 4.4 What gets deleted with what

| Delete | Effect |
|---|---|
| Contact | removed from all groups |
| Group | removed from rules |
| Rule | its group links are deleted; past incidents keep their data (`rule_id` → NULL) |
| Incident | (not deletable in the UI) messages keep their data |

---

## 5. Routes

All pages need a signed-in session (cookie, `SameSite=Strict`, 12 h). Forms use POST and redirect back with a message (`?msg=…`).

### 5.1 Pages
| Method | Path | Page |
|---|---|---|
| GET | `/` | Overview: open alarms, stats, system status, recent SMS (live) |
| GET | `/incidents?state=&from=&to=` | Incident list, filter by state and raise date (live) |
| GET | `/incidents/export?state=&from=&to=` | Download the matching incidents as Excel |
| GET | `/incidents/{id}/report.pdf` | Download one incident as PDF |
| GET | `/incidents/{id}` | Incident detail + SMS timeline (live) |
| GET | `/messages?status=&from=&to=` | SMS log, filter by status and date: the sent time, or queued time if not sent (live). Sorted by that time, so imported old SMS sit at their own dates |
| GET | `/messages/export?status=&from=&to=` | The same list as Excel, all pages |
| GET | `/messages/inbox?from=&to=` | Messages received on the router's SIM, filter by router date. Read live from the router, not stored |
| GET | `/messages/inbox/export?from=&to=` | The SIM inbox as Excel |
| GET | `/alarm-groups?q=` | Alarm × group matrix, filter |
| GET | `/alarm-groups/summary?show=&q=` | Alarm groups → Summary tab, read only: per alarm its type, groups, active recipients, incidents, SMS sent, last alarm and status. Filter: with recipients / no group / all |
| GET | `/alarm-groups/summary/export?show=&q=` | The same summary as Excel, all pages |
| GET | `/people` | Contacts and groups |
| GET | `/settings` | All configuration, test SMS, SIM credit. Superadmin only, like every `/settings` path |
| GET | `/account` | Change own password (every user) |
| GET | `/settings/browse?path=` | Folder picker data: the server's folder names (never files) and which are MConex projects. Empty path = the drives on Windows |
| GET | `/login` | Sign in |

### 5.2 Actions (POST)
| Path | Does |
|---|---|
| `/login`, `/logout` | Session |
| `/rules/import` | **Sync from MConex project** |
| `/rules/delete-gone` | Delete rules marked *not in project* (superadmin only) |
| `/alarm-groups` | Save the matrix: groups per alarm (only the rows that were shown) |
| `/contacts`, `/contacts/{id}/toggle`, `/contacts/{id}/delete` | Contacts |
| `/groups`, `/groups/{id}/delete`, `/groups/{id}/members`, `/groups/{gid}/members/{cid}/delete` | Groups and members |
| `/messages/{id}/retry` | Re-queue a failed SMS |
| `/messages/inbox/delete` | Delete received SMS from the SIM, after a browser confirmation. Only messages the page showed; can't be undone |
| `/settings` | Save configuration |
| `/settings/test-sms` | Queue a plain test SMS |
| `/settings/sim-credit` | Ask the operator for the SIM credit, using the fixed code `balance_ussd`. The reply is shown, not stored |
| `/settings/import-legacy` | Upload the 2012 gateway's Gammu `sentitems` export (.sql). Each SMS becomes a message with `legacy_id` = Gammu ID: shown as *old system*, never retried, left out of Overview and `/healthz`. Re-importing adds nothing twice. Times are UTC when the dump sets `time_zone = "+00:00"` |
| `/account/password` | Change own password |

### 5.3 Machine endpoints
| Method | Path | Auth | Use |
|---|---|---|---|
| GET | `/healthz` | none | Monitoring. `200` OK / `503` degraded. JSON below |
| GET | `/api/changes` | session | Fingerprint for live pages |
| GET | `/static/…` | none | CSS, fonts |

`/healthz` example:
```json
{"alarm_dir_ok": true, "watcher_lag_s": 0.8,
 "router": {"sim": "Inserted", "state": "Connected", "netstate": "Registered, home", "registered": true,
            "operator": "Telkomsel", "network": "4G (LTE)", "signal_dbm": -87, "rsrp_dbm": -123},
 "errors": {}, "queued": 0, "failed": 0, "ok": true}
```
`ok` = alarm folder reachable, watcher ran in the last 60 s, no loop/router errors, and the modem is registered on a network (checked once a minute). `state` is the data connection; SMS only needs `registered`.

### 5.4 RUT240 API used (RutOS 7, verified on firmware RUT2_R_00.07.06.15)
| Call | When |
|---|---|
| `POST /api/login` `{username, password}` → bearer token | before sending; again on HTTP 401 |
| `POST /api/messages/actions/send` `{"data": {"number", "message", "modem": "1-1"}}` | each SMS |
| `GET /api/modems/status` | once a minute, for the health panel |
| `GET /api/messages/status` | when *Messages → Inbox* opens: `id`, `sender`, `message`, `modem_id`, `status`, `date` |
| `GET /api/messages/storage/status` | when *Messages → Inbox* opens: `used`, `total` SIM slots |
| `POST /api/modems/1-1/actions/send_ussd` `{"data": {"ussd": "*888#"}}` → `data.response` | **Check credit** on Settings. Waits up to 70 s. Not yet confirmed on the real router: on 4 Nov it timed out at 90 s, as SMS did |
| `POST /api/messages/actions/remove_messages` `{"data": {"modem_id": "1-1", "sms_id": [1, 0]}}` | Delete or Delete all on *Messages → Inbox* |

---

## 6. Configuration

Edited on the **Settings** page and saved to `config.json` next to the program. Priority: **environment variables > config.json > .env** (`.env` is for development).
Changes apply immediately, except the web port (restart).

| Key | Default | Settings section | Notes |
|---|---|---|---|
| `site_name` | `DJP` | Project | Shown top-left and as `{site}` in SMS |
| `site_tz` | `Asia/Jakarta` | Project | IANA time zone for SMS times, reports and date filters |
| `project_path` | — | MConex | e.g. `C:\Users\mini pc\Documents\Aveva Edge 2020 Projects\DJP` |
| `alarm_dir` | empty = `<project>\Alarm` | MConex | |
| `alarm_start_at` | `end` | MConex | `end` skips today's existing alarms on the very first start |
| `rut_url` | `https://192.168.1.1` | Router | |
| `rut_user`, `rut_password` | — | Router | Password field empty = keep |
| `rut_modem` | `1-1` | Router | |
| `rut_verify_tls` | `false` | Router | Router certificate is self-signed |
| `alarm_sms`, `normal_sms` | time, site, alarm, value | Alerts | Only the 6 placeholders allowed |
| `flood_threshold` | `10` | — | Not on the Settings page; change it in `config.json`, restart needed |
| `send_on_normal` | `true` | Alerts | |
| `repeat_enabled` | `false` | Alerts | Global repeat switch |
| `repeat_interval_min` | `10` | Alerts | 1 to 30 minutes |
| `repeat_max` | `3` | Alerts | 1 to 20 repeats per alarm |
| `web_port` | `8001` | Web server | Restart needed |
| `session_secret` | generated on first start | — | |
| `web_host` | `0.0.0.0` | — | |
| `watch_interval_s`, `tick_interval_s`, `send_interval_s`, `max_send_attempts` | 1 / 10 / 5 / 6 | — | Tuning, file only |
| `balance_ussd` | `*888#` | — | USSD code for the SIM credit button (Telkomsel), file only |
| `demo_login` | — | — | Development only: pre-fills the sign-in form |

`config.json` holds the router password and the session secret, and `smsgw.db` holds phone numbers: **keep it private** (only Administrators/SYSTEM should read the folder).

---

## 7. Logs and monitoring

| Where | What |
|---|---|
| `logs\gateway.log` (next to the exe) | All events. Rotates at 5 MB, keeps 5 old files (`gateway.log.1` … `.5`) |
| Console window / stdout | Same lines, when run by hand |
| **Overview** page | Alarm feed lag, router, SIM/network, queue, loop errors |
| **Messages** page | Every SMS with status, attempts, router error; *Retry* on failed |
| **Incidents** page | Every alarm in the MConex alarm files: active, normalized and acknowledged times; Excel export |
| `GET /healthz` | Machine-readable status for an external monitor |

Format: `2026-11-04 14:05:01,123 INFO app.engine: incident #2 opened: rT2 / T2 Hi Alarm DC lama (rule #555)`

| Level | Message | Means |
|---|---|---|
| INFO | `processed N alarm lines` | Watcher read new lines from the alarm file |
| INFO | `incident #N opened: tag / message (rule #R)` | Alarm will be texted |
| INFO | `unrouted alarm tag / message` | No rule with recipients; nobody texted |
| INFO | `SMS #N sent to +62… (incident I)` | Router accepted the SMS |
| WARNING | `send to +62… failed (k): …` | Router refused/unreachable; will retry |
| ERROR | `SMS #N to +62… FAILED after k attempts: …` | Gave up; visible on Messages, can be retried |
| INFO | `incident #N closed (back to normal)` | |
| WARNING | `flood: N alarms in one read, sending summaries` | Flood guard used |
| ERROR | `watcher failed` / `tick failed` / `sender failed` + traceback | Loop error; loop keeps running, shown on Overview |

---

## 8. Security

- Console passwords: argon2 hashes. Default `admin / admin123` (empty database) and `superadmin / superadmin123` (no superadmin yet) are created at startup; a session signed in with one is sent to `/account` and opens nothing else until the password is changed.
- Session cookie signed with a random secret, `SameSite=Strict`, 12 h.
- All SQL through SQLAlchemy with bound parameters.
- The alarm folder is only read, never written.
- Router TLS verification is off by default (self-signed certificate on the LAN).
- *Known limits:* single role (every user is admin); no CSRF tokens (mitigated by `SameSite=Strict`); console is HTTP on the LAN.

---

## 9. Project structure

```
sms-gateway/
  README.md                 index
  docs/
    PROJECT.md              this file
    DEPLOY-WINDOWS.md       DJP go-live
    project-visual.html     visual version (diagrams); printed to ~/Documents/SMS-Alarm-Gateway-Reference.pdf
    system-design/          DJP design system: mockup, screenshots, theme source, favicon
    tools/build_visual.py   regenerates project-visual.html (python3 docs/tools/build_visual.py docs/project-visual.html)
    tools/make_pdf.py       prints it to PDF (cd gateway && uv run --with playwright python ../docs/tools/make_pdf.py)
    tools/build_protocol.py regenerates the protocol guide (~/Documents/SMS-Gateway-Protocol.html); print_protocol.py prints it to PDF
    samples/                real .alh files (test data)
  gateway/                  ← the service
    run.py                  entry point (python run.py / the .exe)
    pyproject.toml, uv.lock dependencies
    .env.example            development settings
    app/
      main.py               app, logging, lifespan (open DB, default admin, start workers)
      settings.py           settings + config.json save
      db.py                 SQLite engine and locking, init_db
      models.py             tables
      alarm_file.py         .alh parser + incremental reader
      mconex_project.py      tagl.txt parser (Sync)
      engine.py             incidents, routing, SMS text, repeat
      workers.py            watcher / tick / sender threads, health
      rut240.py             router REST client
      web.py                all routes
      reports.py            incidents Excel, incident PDF
      cli.py                init-db, create-user, router-status, simulate
      templates/            Jinja2 pages
      static/app.css, static/fonts/   styles, IBM Plex (OFL)
      static/djp-theme.css, static/djp/, static/favicon.ico   DJP design system (loaded after app.css)
    tests/                  pytest (uses a temporary database)
    packaging/
      sms-gateway.spec      PyInstaller build
      build.bat             builds ..\deploy\sms-gateway.exe on Windows
      smoke-test.ps1        installs and exercises the exe on Windows (GitHub build)
      remove-old-sms-gateway.bat  clears an earlier install on a server; never stops other programs
      wine/                 builds the exe on Linux with Wine in Docker
  deploy/                   ← what goes to the server, one folder per version
    2026-11-09/             current, DJP design (release v2026-11-09)
      sms-gateway.exe       built, not stored in git; double-click to install or update
      INSTALL.txt           install, update, rollback, reinstall
    2026-11-05-generic-design/   previous version, generic design; kept to roll back
  .github/workflows/build-windows.yml   builds the deploy folder on real Windows
```

## 10. Development and tests

```bash
cd gateway
uv sync
uv run python run.py                       # http://localhost:8001
uv run pytest -q                           # 94 tests, uses a temporary database
uv run python -m app.cli simulate rT2 "T2 Hi Alarm DC lama"   # writes a fake line into the alarm folder
```

| Test file | Covers |
|---|---|
| `test_alarm_file.py` | real `.alh` samples (UTF-16 Windows, UTF-8 Linux, 2012 legacy), partial lines, offsets |
| `test_engine.py` | raise/dedup, global repeat, MConex ack lines ignored, normalize, flood, routing, SMS templates and times |
| `test_rut240_and_sender.py` | router client against a fake router, retry/backoff |
| `test_db.py` | UTC times, foreign keys, connection settings, many threads writing at once |
| `test_web.py` | login, default users, superadmin-only Settings, password change, settings save, sync/re-sync (reworded messages), matrix, alarm → SMS flow, date filter, Excel and PDF reports, router inbox, network health, live fingerprint |

## 11. Open items

- [ ] **Deploy (planned 2026-11-05):** follow [DEPLOY-WINDOWS.md](DEPLOY-WINDOWS.md). Watch the router network path and signal, the first Windows build, and the old gateway.
- [ ] **Sends time out at the current signal:** on 4 Nov, SMS #12 failed all 6 attempts and never arrived, and a direct send got no answer in 120 s, while the modem showed `Registered` on 4G (RSRP -116, RSRQ -17, SINR 0). Login, status and an AT query answered normally, but a USSD credit check also got no answer in 90 s, so the hang is in what needs a reply from the mobile network. Fix the signal, or check the SIM and operator, before go-live.
- [ ] `/healthz` reports OK while the modem is `Registered` but has no usable service, or sends are failing (it did during SMS #12).
- [ ] No automatic database backup: see the README.
- [ ] Decide on HI to LO: MConex logs two alarms, so the gateway sends Normalise, then LO about 11 s later.
- [ ] Dedicated SMS-only router user instead of `admin`.
- [ ] Real contact list and groups, entered on site.
- [ ] Alembic before the next schema change in production.
- [ ] Delete `password.txt` (plain-text credentials), now in `../sms-gateway-archive/credentials/`; change the SMB `smsreader` password (it was shared in chat).

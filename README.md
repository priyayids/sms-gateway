# sms-gateway

Sends SMS for MConex alarms through a Teltonika RUT240 router. It is one-way, with optional repeat.

**To install it, double-click `sms-gateway.exe` from [deploy/2026-12-04/](deploy/2026-12-04/) on the server. Guide: [deploy/2026-12-04/INSTALL.txt](deploy/2026-12-04/INSTALL.txt).**

| Doc | What |
|---|---|
| [docs/PROJECT.md](docs/PROJECT.md) | **Project reference**: architecture, flows, ERD and schema, routes, configuration, logs, code map |
| [docs/DEPLOY-WINDOWS.md](docs/DEPLOY-WINDOWS.md) | **DJP go-live**: prepare, site checks, cut over from the old gateway, rollback |
| [deploy/2026-12-04/](deploy/2026-12-04/) | **What goes to the server** (current: Incidents from the alarm files with a year-long Excel export, group order, Overview lists every alarm not normalized; on top of 2026-11-29 QA fixes and 2026-11-26, which brought MConex naming, superadmin, port 8001, alarm summary, old SMS import and Excel exports): the exe, which installs itself, and `INSTALL.txt` with update, rollback and reinstall |
| [deploy/2026-11-09/](deploy/2026-11-09/) | Previous version, DJP design. Kept to roll back |
| [deploy/2026-11-05-generic-design/](deploy/2026-11-05-generic-design/) | Older version, generic design |
| [docs/system-design/](docs/system-design/) | DJP design system: mockup, screenshots, theme source, favicon |
| [gateway/README.md](gateway/README.md) | **Install and operate**: components, steps, configuration format, database backup, troubleshooting |
| [docs/samples/](docs/samples/) | Real alarm history files (`.alh`) used as test data |

MConex and its project run separately on the production server and aren't part of this repository.

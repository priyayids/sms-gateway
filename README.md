# sms-gateway

Sends SMS for AVEVA Edge alarms through a Teltonika RUT240 router. It is one-way, with optional repeat.

**To install it, double-click `sms-gateway.exe` from [deploy/2026-11-09/](deploy/2026-11-09/) (or the [v2026-11-09 release](https://github.com/priyayids/sms-gateway/releases/tag/v2026-11-09)) on the server. Guide: [deploy/2026-11-09/INSTALL.txt](deploy/2026-11-09/INSTALL.txt).**

| Doc | What |
|---|---|
| [docs/PROJECT.md](docs/PROJECT.md) | **Project reference**: architecture, flows, ERD and schema, routes, configuration, logs, code map |
| [docs/DEPLOY-WINDOWS.md](docs/DEPLOY-WINDOWS.md) | **DJP go-live**: prepare, site checks, cut over from the old gateway, rollback |
| [deploy/2026-11-09/](deploy/2026-11-09/) | **What goes to the server** (current, DJP design): the exe, which installs itself, and `INSTALL.txt` with update, rollback and reinstall |
| [deploy/2026-11-05-generic-design/](deploy/2026-11-05-generic-design/) | Previous version, generic design. Kept only to roll back |
| [docs/system-design/](docs/system-design/) | DJP design system: mockup, screenshots, theme source, favicon |
| [gateway/README.md](gateway/README.md) | **Install and operate**: components, steps, configuration format, database backup, troubleshooting |
| [docs/samples/](docs/samples/) | Real alarm history files (`.alh`) used as test data |

AVEVA Edge and its project run separately on the production server and aren't part of this repository.

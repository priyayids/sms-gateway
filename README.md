# sms-gateway

Sends SMS for AVEVA Edge alarms through a Teltonika RUT240 router. It is one-way, with optional repeat.

**To install it, start with [gateway/README.md](gateway/README.md).**

| Doc | What |
|---|---|
| [docs/PROJECT.md](docs/PROJECT.md) | **Project reference**: architecture, flows, ERD and schema, routes, configuration, logs, code map |
| [docs/DEPLOY-WINDOWS.md](docs/DEPLOY-WINDOWS.md) | **DJP go-live**: prepare, site checks, cut over from the old gateway, rollback |
| [deploy/](deploy/) | **What goes to the server**: exe, install scripts, short guide `INSTALL.txt` |
| [gateway/README.md](gateway/README.md) | **Install and operate**: components, steps, configuration format, database backup, troubleshooting |
| [docs/samples/](docs/samples/) | Real alarm history files (`.alh`) used as test data |

AVEVA Edge and its project run separately on the production server and aren't part of this repository.

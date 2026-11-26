"""Windows one-click install. Double-click the exe to install or update, then use the desktop shortcut.

  (no arguments)   install or update: copy to C:\\SMSGateway, startup task, firewall, shortcuts, start
  --open PORT      desktop shortcut: open the console, starting the gateway first if it's stopped
  --stop           Start Menu: stop the gateway
  --uninstall      Start Menu: remove task, firewall rule and shortcuts; keep the data
  --service        Scheduled Task: run the server and restart it whenever it dies
"""

import base64
import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

INSTALL_DIR = Path(r"C:\SMSGateway")
TASK = "SMS Gateway"
START_WAIT_S = 90
STOP_WAIT_S = 15
RESTART_DELAY_S = 15

# Starts at boot as SYSTEM with no login. config.json holds passwords, so only SYSTEM and Administrators can read the
# folder's contents; normal users can only reach the exe, which the desktop shortcut runs without a UAC prompt.
INSTALL_PS = r"""
$ErrorActionPreference = "Stop"
$dir = "C:\SMSGateway"; $exe = "$dir\sms-gateway.exe"; $port = @PORT@

icacls $dir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(RX)" | Out-Null
if ($LASTEXITCODE) { throw "Couldn't set the folder permissions" }
icacls $exe /grant "*S-1-5-32-545:(RX)" | Out-Null
if ($LASTEXITCODE) { throw "Couldn't set the program permissions" }

$action = New-ScheduledTaskAction -Execute $exe -Argument "--service" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtStartup
# ExecutionTimeLimit 0 = never kill it (the default stops tasks after 3 days)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName "SMS Gateway" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null

Get-NetFirewallRule -DisplayName "SMS Gateway" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "SMS Gateway" -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow | Out-Null

$shell = New-Object -ComObject WScript.Shell
function New-Link($path, $arguments) {
    $link = $shell.CreateShortcut($path); $link.TargetPath = $exe; $link.Arguments = $arguments
    $link.WorkingDirectory = $dir; $link.Save()
}
$desktop = Join-Path ([Environment]::GetFolderPath("CommonDesktopDirectory")) "SMS Gateway.lnk"
$menu = Join-Path ([Environment]::GetFolderPath("CommonPrograms")) "SMS Gateway"
New-Item -ItemType Directory -Force $menu | Out-Null
New-Link $desktop "--open $port"
New-Link "$menu\Stop SMS Gateway.lnk" "--stop"
New-Link "$menu\Uninstall SMS Gateway.lnk" "--uninstall"

Start-ScheduledTask -TaskName "SMS Gateway"
# Explorer runs the shortcut un-elevated: the browser shouldn't open as Administrator
Start-Process explorer.exe "`"$desktop`""
"""

UNINSTALL_PS = r"""
Unregister-ScheduledTask -TaskName "SMS Gateway" -Confirm:$false -ErrorAction SilentlyContinue
Get-NetFirewallRule -DisplayName "SMS Gateway" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Remove-Item (Join-Path ([Environment]::GetFolderPath("CommonDesktopDirectory")) "SMS Gateway.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("CommonPrograms")) "SMS Gateway") -Recurse -Force -ErrorAction SilentlyContinue
exit 0
"""


def _box(text: str) -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, text, "SMS Gateway", 0x10040)  # MB_ICONINFORMATION | MB_SETFOREGROUND


def _is_admin() -> bool:
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _elevate(program: str, params: str) -> None:
    import ctypes

    # At or below 32 means it didn't start, usually because the UAC prompt was answered No
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", program, params, None, 0) <= 32:
        raise RuntimeError("SMS Gateway needs Administrator approval for this. Try again and answer Yes.")


def _run(*command: str) -> subprocess.CompletedProcess:
    # stdin is explicit because the windowless exe has no standard streams to inherit
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          creationflags=subprocess.CREATE_NO_WINDOW)


def _powershell(script: str) -> None:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()  # avoids every command-line quoting problem
    done = _run("powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-OutputFormat", "Text", "-EncodedCommand", encoded)
    if done.returncode:
        raise RuntimeError(f"Windows refused a setup step:\n\n{(done.stderr or done.stdout).strip()[:800]}")


def _listening(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def _port() -> int:
    config = INSTALL_DIR / "config.json"
    if not config.exists():
        return 8001
    return json.loads(config.read_text(encoding="utf-8-sig")).get("web_port") or 8001


def _wait_until_free(port: int) -> bool:
    for _ in range(STOP_WAIT_S):
        if not _listening(port):
            return True
        time.sleep(1)
    return False


def _stop_gateway() -> None:
    _run("schtasks", "/End", "/TN", TASK)
    # Only SYSTEM's copy is the running gateway: this process has the same name and must survive
    _run("taskkill", "/F", "/IM", "sms-gateway.exe", "/FI", r"USERNAME eq NT AUTHORITY\SYSTEM")


def _copy_exe() -> None:
    source, target = Path(sys.executable), INSTALL_DIR / "sms-gateway.exe"
    if target.exists() and source.resolve() == target.resolve():
        return
    partial = target.with_suffix(".new")
    for attempt in range(10):
        try:
            shutil.copyfile(source, partial)
            os.replace(partial, target)  # never leaves a half-copied exe in place
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(1)  # Windows keeps a killed exe locked for a moment


def install() -> None:
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    port = _port()
    _stop_gateway()
    if not _wait_until_free(port):
        raise RuntimeError(f"Port {port} is used by another program. Close it, or set another web_port in "
                           f"{INSTALL_DIR}\\config.json, then run this again.")
    _copy_exe()
    _powershell(INSTALL_PS.replace("@PORT@", str(port)))


def stop() -> None:
    _stop_gateway()
    if not _wait_until_free(_port()):
        raise RuntimeError("The gateway didn't stop. Restart the server, or see the troubleshooting guide.")
    _box("SMS Gateway is stopped, so no SMS will be sent.\n\nDouble-click the desktop shortcut to start it again.")


def uninstall() -> None:
    _stop_gateway()
    _powershell(UNINSTALL_PS)


def open_console(port: int) -> None:
    if not _listening(port):
        _elevate("schtasks.exe", f'/Run /TN "{TASK}"')
    for _ in range(START_WAIT_S):
        if _listening(port):
            webbrowser.open(f"http://localhost:{port}")
            return
        time.sleep(1)
    raise RuntimeError(f"SMS Gateway didn't start. See {INSTALL_DIR}\\logs\\gateway.log")


def supervise() -> None:
    """Task Scheduler's restart setting isn't reliable once a program has started, so the task runs this loop instead."""
    log = Path(sys.executable).parent / "logs" / "gateway.log"
    while True:
        try:
            result = f"exited with code {subprocess.run([sys.executable, '--serve']).returncode}"
        except OSError as e:
            result = f"couldn't start: {e}"
        try:
            log.parent.mkdir(exist_ok=True)
            with log.open("a", encoding="utf-8") as f:  # safe: the server that also writes this file isn't running now
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} ERROR supervisor: server {result}, "
                        f"restarting in {RESTART_DELAY_S} s\n")
        except OSError:
            pass  # a full disk or locked log must not stop the restart
        time.sleep(RESTART_DELAY_S)


def main(argv: list[str]) -> None:
    actions = {"--install": install, "--stop": stop, "--uninstall": uninstall}
    try:
        command = argv[0] if argv else "--install"
        if command == "--open":
            open_console(int(argv[1]))
        elif command not in actions:
            raise RuntimeError(f"Unknown option: {command}")
        elif _is_admin():
            actions[command]()
        else:
            _elevate(sys.executable, command)
    except Exception as e:
        _box(str(e))
        sys.exit(1)

import pytest

from app import installer


@pytest.fixture
def win(monkeypatch, tmp_path):
    """Replace every Windows call with a recorder."""
    calls = {"run": [], "ps": [], "elevate": [], "box": [], "browser": []}
    source = tmp_path / "Downloads" / "sms-gateway.exe"
    source.parent.mkdir()
    source.write_text("new")
    monkeypatch.setattr(installer, "INSTALL_DIR", tmp_path / "SMSGateway")
    monkeypatch.setattr(installer.sys, "executable", str(source))
    monkeypatch.setattr(installer, "_run", lambda *c: calls["run"].append(c))
    monkeypatch.setattr(installer, "_powershell", calls["ps"].append)
    monkeypatch.setattr(installer, "_elevate", lambda *a: calls["elevate"].append(a))
    monkeypatch.setattr(installer, "_box", calls["box"].append)
    monkeypatch.setattr(installer, "_is_admin", lambda: True)
    monkeypatch.setattr(installer, "_listening", lambda port: False)
    monkeypatch.setattr(installer.time, "sleep", lambda s: None)
    monkeypatch.setattr(installer.webbrowser, "open", calls["browser"].append)
    return calls


def test_double_click_without_admin_asks_uac_and_changes_nothing(win, monkeypatch):
    monkeypatch.setattr(installer, "_is_admin", lambda: False)
    installer.main([])
    assert win["elevate"] == [(installer.sys.executable, "--install")]
    assert not win["ps"] and not win["run"]
    assert not installer.INSTALL_DIR.exists()


def test_install_copies_exe_then_sets_up_startup_firewall_shortcut(win):
    installer.main([])
    assert (installer.INSTALL_DIR / "sms-gateway.exe").read_text() == "new"
    script = win["ps"][0]
    assert "$port = 8001" in script and "@PORT@" not in script
    assert '-Argument "--service"' in script
    assert '"--open $port"' in script
    assert "*S-1-5-32-544:(OI)(CI)F" in script  # config.json holds passwords
    assert win["box"] == []


def test_update_replaces_exe_keeps_data_and_uses_configured_port(win):
    d = installer.INSTALL_DIR
    d.mkdir()
    (d / "sms-gateway.exe").write_text("old")
    (d / "config.json").write_bytes(b'\xef\xbb\xbf{"web_port": 8123}')  # Notepad adds a BOM
    (d / "smsgw.db").write_text("data")
    installer.main([])
    assert (d / "sms-gateway.exe").read_text() == "new"
    assert (d / "smsgw.db").read_text() == "data"
    assert not (d / "sms-gateway.new").exists()
    assert "$port = 8123" in win["ps"][0]
    assert win["run"][0][0] == "schtasks"  # the old one is stopped before the copy


def test_running_the_installed_exe_does_not_copy_over_itself(win, monkeypatch):
    d = installer.INSTALL_DIR
    d.mkdir()
    (d / "sms-gateway.exe").write_text("same")
    monkeypatch.setattr(installer.sys, "executable", str(d / "sms-gateway.exe"))
    installer.main([])
    assert (d / "sms-gateway.exe").read_text() == "same"
    assert win["ps"]


def test_port_taken_by_another_program_stops_before_any_change(win, monkeypatch):
    monkeypatch.setattr(installer, "_listening", lambda port: True)
    with pytest.raises(SystemExit):
        installer.main([])
    assert "Port 8001" in win["box"][0]
    assert not win["ps"]
    assert not (installer.INSTALL_DIR / "sms-gateway.exe").exists()


def test_stop_never_kills_this_process(win):
    installer._stop_gateway()
    kill = win["run"][1]
    assert kill[0] == "taskkill" and "SYSTEM" in kill[-1]


def test_shortcut_opens_browser_without_uac_when_running(win, monkeypatch):
    monkeypatch.setattr(installer, "_listening", lambda port: True)
    monkeypatch.setattr(installer, "_is_admin", lambda: False)
    installer.main(["--open", "8001"])
    assert win["browser"] == ["http://localhost:8001"]
    assert win["elevate"] == []


def test_shortcut_starts_a_stopped_gateway_then_opens_browser(win, monkeypatch):
    answers = iter([False, False, True])
    monkeypatch.setattr(installer, "_listening", lambda port: next(answers))
    installer.main(["--open", "8001"])
    assert win["elevate"] == [("schtasks.exe", '/Run /TN "SMS Gateway"')]
    assert win["browser"] == ["http://localhost:8001"]


def test_shortcut_explains_when_it_never_starts(win):
    with pytest.raises(SystemExit):
        installer.main(["--open", "8001"])
    assert "gateway.log" in win["box"][0]
    assert win["browser"] == []


def test_uac_refused_is_explained(win, monkeypatch):
    def refused(*a):
        raise RuntimeError("needs Administrator approval")

    monkeypatch.setattr(installer, "_is_admin", lambda: False)
    monkeypatch.setattr(installer, "_elevate", refused)
    with pytest.raises(SystemExit):
        installer.main([])
    assert "approval" in win["box"][0]


def test_uninstall_keeps_data_and_stop_says_so(win):
    d = installer.INSTALL_DIR
    d.mkdir()
    (d / "smsgw.db").write_text("data")
    installer.main(["--uninstall"])
    assert win["ps"] == [installer.UNINSTALL_PS]
    assert (d / "smsgw.db").exists()
    installer.main(["--stop"])
    assert "stopped" in win["box"][0]


def test_supervisor_restarts_a_dead_server_and_logs_why(win, monkeypatch, tmp_path):
    class Done(Exception):
        pass

    results = iter([1, OSError("blocked by antivirus"), Done()])
    started = []

    def run(command):
        started.append(command)
        result = next(results)
        if isinstance(result, Exception):
            raise result
        return type("Done", (), {"returncode": result})

    monkeypatch.setattr(installer.subprocess, "run", run)
    with pytest.raises(Done):
        installer.supervise()
    assert started == [[installer.sys.executable, "--serve"]] * 3
    log = (tmp_path / "Downloads" / "logs" / "gateway.log").read_text()
    assert "exited with code 1" in log and "blocked by antivirus" in log

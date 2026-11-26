import json
import os
import secrets
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, JsonConfigSettingsSource, SettingsConfigDict

# Folder holding config.json, .env, smsgw.db and logs/: next to the .exe when frozen, else the working directory.
HOME = Path(os.environ.get("SMSGW_HOME") or (Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()))
CONFIG_FILE = HOME / "config.json"
DB_FILE = HOME / "smsgw.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=HOME / ".env", extra="ignore", json_file=CONFIG_FILE)

    session_secret: str = "change-me"

    # MConex project folder (has Database\tagl.txt and Alarm\alYYMMDD.alh)
    project_path: str = ""
    # alarm history folder; empty = <project_path>\Alarm
    alarm_dir: str = ""
    alarm_start_at: str = "end"  # "end" = skip history already in today's file on first start
    site_name: str = "DJP"
    site_tz: str = "Asia/Jakarta"
    send_on_normal: bool = True
    flood_threshold: int = 10  # more new alarms than this in one read → one summary SMS per group
    # SMS texts; placeholders: {time} {site} {tag} {message} {value} {id}
    alarm_sms: str = "{time} ({site})\n{message} > Alarm\nValue: {value}"
    normal_sms: str = "{time} ({site})\n{message} > Normalise\nValue: {value}"
    # resend the alarm SMS while the alarm stays active; limits are enforced on the Settings page
    repeat_enabled: bool = False
    repeat_interval_min: int = 10
    repeat_max: int = 3

    rut_url: str = "https://192.168.1.1"
    rut_user: str = ""
    rut_password: str = ""
    rut_modem: str = "1-1"
    rut_verify_tls: bool = False  # router uses a self-signed certificate

    demo_login: str = ""  # "user:password" prefilled on the login page; development only, never in production

    web_host: str = "0.0.0.0"
    web_port: int = 8001

    watch_interval_s: float = 1.0
    tick_interval_s: float = 10.0
    send_interval_s: float = 5.0
    max_send_attempts: int = 6
    balance_ussd: str = "*888#"  # Telkomsel; other operators use another code
    run_workers: bool = True  # tests turn this off

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings):
        # real env vars > config.json (edited in the UI) > .env
        return init_settings, env_settings, JsonConfigSettingsSource(settings_cls), dotenv_settings

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.site_tz)

    @property
    def alarm_path(self) -> Path:
        if self.alarm_dir:
            return Path(self.alarm_dir)
        return Path(self.project_path) / "Alarm" if self.project_path else Path("Alarm")


def save(changes: dict) -> None:
    """Merge `changes` into config.json and apply them to the live settings object."""
    new = Settings.model_validate({**settings.model_dump(), **changes})  # raises on bad values before writing
    ZoneInfo(new.site_tz)  # raises on an unknown time zone
    data = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    data.update(changes)
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    for k, v in new.model_dump().items():
        setattr(settings, k, v)


settings = Settings()

# a fresh install must not run with the published default secret
if settings.session_secret == "change-me":
    save({"session_secret": secrets.token_urlsafe(24)})

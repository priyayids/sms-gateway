"""Admin commands:  python -m app.cli
  init-db | create-user <name> | router-status
  simulate <tag> <message> [raise|normal] ["dd/mm/yyyy|HH:MM:SS.000" of the raise]
"""

import getpass
import json
import sys
from datetime import datetime

from sqlalchemy import select

from app.alarm_file import file_name
from app.db import SessionLocal, init_db
from app.models import Incident, User
from app.rut240 import Rut240
from app.settings import settings
from app.web import hasher


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "init-db":
        init_db()
        print("tables ready")
    elif cmd == "create-user" and len(argv) == 2:
        init_db()
        pw = getpass.getpass("password: ")
        if len(pw) < 8 or pw != getpass.getpass("again: "):
            print("passwords differ or are shorter than 8 characters")
            return 1
        with SessionLocal() as s:
            u = s.scalar(select(User).where(User.username == argv[1])) or User(username=argv[1])
            u.password_hash = hasher.hash(pw)
            s.add(u)
            s.commit()
        print(f"user {argv[1]} saved")
    elif cmd == "simulate" and len(argv) >= 3:
        # append an MConex-format line to today's alarm file (for testing without MConex)
        tag, message = argv[1], argv[2]
        kind = argv[3] if len(argv) > 3 else "raise"  # raise | normal
        fmt = "%d/%m/%Y|%H:%M:%S.%f"
        now_dt = datetime.now(settings.tz)
        raised = argv[4] if len(argv) > 4 else now_dt.strftime(fmt)[:-3]
        if kind != "raise" and len(argv) <= 4:  # normal must repeat the raise time of the alarm
            with SessionLocal() as s:
                inc = s.scalar(select(Incident).where(Incident.tag == tag, Incident.message == message)
                               .order_by(Incident.id.desc()))
            if inc is None:
                print("no incident with that tag/message yet; raise it first")
                return 1
            raised = inc.raised_at.astimezone(settings.tz).strftime(fmt)[:-3]
        now = now_dt.strftime(fmt)[:-3]
        blank = "          |            "
        active = "0" if kind == "normal" else "1"
        norm = now if kind == "normal" else blank
        bias = -int(datetime.now(settings.tz).utcoffset().total_seconds() // 60)
        line = (f"005|{raised}|{tag}|{message}|1|{active}|1.000000|1|0|a|2|1|{norm}|{blank}|"
                f"simulator| |simulator| |0.000000|{bias}|0|0:0:0:0|substate||")
        path = settings.alarm_path / file_name(datetime.now(settings.tz).date())
        new = not path.exists()
        with path.open("ab") as fh:
            if new:
                fh.write("﻿Alarm Summary\r\n\r\n".encode())
            fh.write((line + "\r\n").encode())
        print(f"{kind}: {tag} / {message} (raised {raised}) → {path}")
    elif cmd == "router-status":
        r = Rut240(settings.rut_url, settings.rut_user, settings.rut_password, settings.rut_modem, settings.rut_verify_tls)
        print(json.dumps(r.status(), indent=1))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

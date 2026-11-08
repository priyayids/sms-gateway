# PyInstaller build: pyinstaller packaging/sms-gateway.spec  (run on Windows to get sms-gateway.exe)
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.dirname(SPECPATH)  # the gateway folder
datas = [(os.path.join(ROOT, "app", "templates"), "app/templates"), (os.path.join(ROOT, "app", "static"), "app/static")]
binaries = []
hiddenimports = collect_submodules("uvicorn") + ["app.models", "sqlite3"]
for pkg in ("tzdata", "argon2", "openpyxl", "reportlab"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis([os.path.join(ROOT, "run.py")], pathex=[ROOT], binaries=binaries, datas=datas, hiddenimports=hiddenimports)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="sms-gateway", console=False, upx=False)

set -e
P='wine /py/tools/python.exe'
xvfb-run -a true || true
$P -c "import sys,platform;print(sys.version,platform.platform())"
$P -m pip --version || $P -m ensurepip
$P -m pip install -q --no-warn-script-location --disable-pip-version-check -r /work/req.txt 2>&1 | tail -3
cd /work/src/gateway
$P -m PyInstaller --noconfirm --distpath 'Z:\work\out' --workpath 'Z:\tmp\b' 'packaging\sms-gateway.spec' 2>&1 | tail -4
ls -la /work/out

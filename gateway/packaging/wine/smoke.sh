# Run the built exe under Wine with a dead router address: it can't send SMS.
set -u
H=/tmp/run; mkdir -p $H/alarm; cp /work/out/sms-gateway.exe $H/; cd $H
echo '{"alarm_dir":"Z:\\tmp\\run\\alarm","rut_url":"https://127.0.0.1:9","rut_user":"x","rut_password":"x","web_port":8001}' > config.json
# Started by Windows with no terminal, like the Scheduled Task. Wine fails if started directly with redirected streams.
wine cmd /c start /b sms-gateway.exe --service > out.log 2>&1 &
for i in $(seq 1 90); do curl -s -m2 -o /dev/null localhost:8001/login && break; sleep 2; done
J=$H/cj; curl -s -o /dev/null -w 'login %{http_code}\n' -c $J -d 'username=superadmin&password=superadmin123' localhost:8001/login
# a default password opens only /account: change it, or every page below is a redirect
curl -s -o /dev/null -b $J -w "default pw: %{http_code} %{redirect_url}\n" localhost:8001/incidents
curl -s -o /dev/null -b $J -c $J -w 'password %{http_code} %{redirect_url}\n' -d 'current=superadmin123&new=smoke-pass1&new2=smoke-pass1' localhost:8001/account/password
for p in / /incidents /messages /messages/inbox /alarm-groups /alarm-groups/summary /people /settings /settings/browse?path=Z:%5Ctmp; do curl -s -o /dev/null -b $J -w "%{http_code} $p\n" "localhost:8001$p"; done
D=$(TZ=Asia/Jakarta date +%d/%m/%Y); T=$(TZ=Asia/Jakarta date +%H:%M:%S.000); F=alarm/al$(TZ=Asia/Jakarta date +%y%m%d).alh
python3 -c "open('$F','wb').write('\ufeffAlarm Summary\r\n\r\n'.encode('utf-16-le'))"; sleep 4
python3 -c "open('$F','ab').write('005|$D|$T|rSMOKE|Smoke test alarm|1|1|28.000000|1|0|a|2|1|          |            |          |            |x| |x| |0.000000|-420|0|1:0:0:2| ||\r\n'.encode('utf-16-le'))"; sleep 6
curl -s -b $J localhost:8001/incidents | grep -c 'Smoke test alarm'
curl -s -b $J -o x.xlsx -w 'xlsx %{http_code} %{size_download}\n' localhost:8001/incidents/export
for p in /messages/export /alarm-groups/summary/export; do curl -s -b $J -o y.xlsx -w "xlsx %{http_code} %{size_download} $p\n" localhost:8001$p; done
curl -s -b $J -o r.pdf -w 'pdf %{http_code} %{size_download}\n' localhost:8001/incidents/1/report.pdf
curl -s -m5 localhost:8001/healthz | cut -c1-200; echo
ls -la $H | cut -c20-; grep -ciE 'traceback|database is locked' logs/gateway.log; tail -4 logs/gateway.log | cut -c1-130

# Crash the server: the supervisor must bring it back
PID=$(grep -a 'Started server process' logs/gateway.log | tail -1 | sed 's/.*\[\([0-9]*\)\].*/\1/')
wine taskkill /F /PID "$PID" > /dev/null 2>&1; sleep 2
echo "after kill: $(curl -s -m2 -o /dev/null -w '%{http_code}' localhost:8001/login)"
for i in $(seq 1 40); do [ "$(curl -s -m2 -o /dev/null -w '%{http_code}' localhost:8001/login)" = 200 ] && break; sleep 2; done
echo "after restart: $(curl -s -m2 -o /dev/null -w '%{http_code}' localhost:8001/login)"
grep -a 'supervisor' logs/gateway.log | cut -c1-110

echo "--- out.log"; tail -5 out.log | cut -c1-200

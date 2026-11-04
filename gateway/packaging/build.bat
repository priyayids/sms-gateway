@echo off
rem Build dist\sms-gateway.exe on a Windows PC with uv installed (https://docs.astral.sh/uv/).
cd /d "%~dp0.."
uv sync --group build --python 3.12 || exit /b 1
uv run pyinstaller --noconfirm --distpath dist --workpath build packaging\sms-gateway.spec || exit /b 1
copy /y packaging\install-service.ps1 dist\ >nul
copy /y packaging\uninstall-service.ps1 dist\ >nul
echo.
echo Done: dist\sms-gateway.exe  (copy the dist folder to the gateway PC, e.g. C:\SMSGateway)

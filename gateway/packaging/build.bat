@echo off
rem Build ..\deploy\sms-gateway.exe on a Windows PC with uv installed (https://docs.astral.sh/uv/).
cd /d "%~dp0.."
uv sync --group build --python 3.12 || exit /b 1
uv run pyinstaller --noconfirm --distpath ..\deploy --workpath build packaging\sms-gateway.spec || exit /b 1
echo.
echo Done: the deploy folder is ready to copy to the server.

@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
if not exist ".env" copy ".env.example" ".env"
echo.
echo Setup complete. Open .env and set NGROK_AUTHTOKEN if needed.
echo Then run start.bat or main_app.py in PyCharm.
pause
exit /b 0
:error
echo Setup failed. Check Python installation and internet connection.
pause
exit /b 1

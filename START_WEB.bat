@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m uvicorn web_app:app --host 0.0.0.0 --port 8088
) else (
    python -m uvicorn web_app:app --host 0.0.0.0 --port 8088
)
pause

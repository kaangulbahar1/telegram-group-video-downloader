@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo First run: setting things up. This takes a minute...
    python -m venv .venv || goto :nopython
    ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :failed
)
".venv\Scripts\python.exe" tg_videos.py
goto :end

:nopython
echo.
echo Python was not found. Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" in the installer, then run this again.
goto :end

:failed
echo.
echo Installing the required packages failed. Check your internet connection and run this again.
rmdir /s /q .venv

:end
echo.
pause

@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating the local Python environment...
    py -3 -m venv .venv
    if errorlevel 1 goto :failed
)

if not exist ".venv\.dependencies-installed" (
    echo Installing application dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    if errorlevel 1 goto :failed
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :failed
    echo ready> ".venv\.dependencies-installed"
)

start "" ".venv\Scripts\pythonw.exe" "%~dp0aut_internet_gui.py"
exit /b 0

:failed
echo.
echo Setup failed. Check that Python 3.10+ and internet access are available.
pause
exit /b 1

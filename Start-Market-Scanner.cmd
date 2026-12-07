@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "POE2_BASE_PY=python"
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set "POE2_BASE_PY=%LocalAppData%\Programs\Python\Python313\python.exe"
set "POE2_PY=%~dp0.venv\Scripts\python.exe"

if not exist "%POE2_PY%" (
    echo Creating local Python environment...
    "%POE2_BASE_PY%" -m venv "%~dp0.venv"
    if errorlevel 1 goto failed
)

"%POE2_PY%" -c "import streamlit" >nul 2>nul
if errorlevel 1 (
    echo Installing Streamlit...
    "%POE2_PY%" -m pip install --disable-pip-version-check --retries 1 --timeout 10 -r "%~dp0requirements.txt"
    if errorlevel 1 goto failed
)

"%POE2_PY%" -m streamlit run "%~dp0app.py" --server.address 127.0.0.1 --browser.gatherUsageStats false
if errorlevel 1 goto failed
exit /b 0

:failed
echo Could not start PoE 2 Market Scanner. See the error above.
if /i not "%~1"=="--no-pause" pause
exit /b 1


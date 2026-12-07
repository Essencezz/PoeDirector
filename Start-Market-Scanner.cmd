@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "POE2_BASE_PY=python"
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set "POE2_BASE_PY=%LocalAppData%\Programs\Python\Python313\python.exe"
set "POE2_ENV=%LocalAppData%\PoeDirector\venv"
set "POE2_PY=%POE2_ENV%\Scripts\python.exe"

if not exist "%POE2_PY%" (
    echo Creating local Python environment...
    "%POE2_BASE_PY%" -m venv "%POE2_ENV%"
    if errorlevel 1 goto failed
)

"%POE2_PY%" -c "import streamlit, webview" >nul 2>nul
if errorlevel 1 (
    echo Installing application dependencies...
    "%POE2_PY%" -m pip install --disable-pip-version-check --retries 1 --timeout 10 -r "%~dp0requirements.txt"
    if errorlevel 1 goto failed
)

"%POE2_PY%" "%~dp0desktop.py"
if errorlevel 1 goto failed
exit /b 0

:failed
echo Could not start PoE 2 Market Scanner. See the error above.
if /i not "%~1"=="--no-pause" pause
exit /b 1


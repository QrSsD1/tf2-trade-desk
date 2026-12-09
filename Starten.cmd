@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys,struct; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12)) and struct.calcsize('P') == 8 else 1)"
    if not errorlevel 1 goto dependencies
    echo Die vorhandene Python-Umgebung ist nicht kompatibel und wird gesichert.
    ren .venv .venv-backup-%RANDOM%
    if errorlevel 1 goto failed
)
echo Trade Desk wird eingerichtet. Der erste Start kann einige Minuten dauern.
where py >nul 2>nul
if errorlevel 1 goto pythonpath
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if not errorlevel 1 (
    py -3.12 -m venv .venv
    if errorlevel 1 goto failed
    goto dependencies
)
py -3.11 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if errorlevel 1 goto pythonpath
py -3.11 -m venv .venv
if errorlevel 1 goto failed
goto dependencies
:pythonpath
python -c "import sys,struct; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12)) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
if errorlevel 1 (
    echo Bitte Python 3.12 oder 3.11 in der 64-Bit-Version installieren.
    goto failed
)
python -m venv .venv
if errorlevel 1 goto failed
:dependencies
fc /b requirements.txt .venv\installed-requirements.txt >nul 2>&1
if not errorlevel 1 goto start
echo Python-Pakete werden installiert ...
".venv\Scripts\python.exe" -m pip install --upgrade "pip>=26.2"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
copy /y requirements.txt .venv\installed-requirements.txt >nul
:start
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1
if not errorlevel 1 exit /b 0
:failed
echo Start fehlgeschlagen. Pruefe die Meldung oben. Python 3.11 oder 3.12 und Internet werden fuer die Einrichtung empfohlen.
pause
exit /b 1

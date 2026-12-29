@echo off
setlocal
cd /d "%~dp0"
title UPM platform setup

REM Find a real Python (the Microsoft Store "python" shortcut does not count)
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY (
  python --version >nul 2>nul && set PY=python
)
if not defined PY (
  echo.
  echo Python is not installed on this computer.
  echo.
  echo Install it first:
  echo   1. Go to https://www.python.org/downloads/ and download Python 3.12 or newer
  echo   2. Run the installer and TICK "Add python.exe to PATH" on the first screen
  echo   3. Close this window, then double-click run_setup.bat again
  echo.
  echo Or, in a terminal, run:  winget install Python.Python.3.12
  echo.
  pause
  exit /b 1
)
echo Using: %PY%

if exist venv\Scripts\python.exe (
  echo Virtual environment already exists.
) else (
  if exist venv rmdir /s /q venv
  echo [1/6] Creating virtual environment...
  %PY% -m venv venv || goto :fail
)
call venv\Scripts\activate.bat

echo [2/6] Installing requirements...
python -m pip install -r requirements.txt || goto :fail

echo [3/6] Creating migrations...
python manage.py makemigrations accounts complaints || goto :fail

echo [4/6] Applying migrations...
python manage.py migrate || goto :fail

echo [5/6] Loading demo data...
python manage.py seed_demo || goto :fail

echo [6/6] Running tests (all of them should pass)...
python manage.py test

echo.
echo Starting the platform at http://127.0.0.1:8000  (close the new server window to stop it)
start "UPM platform server" cmd /k "cd /d %~dp0 && call venv\Scripts\activate.bat && python manage.py runserver"
timeout /t 4 >nul
start http://127.0.0.1:8000
echo.
echo Demo logins:  admin / admin12345   and   ali / resident12345
pause
exit /b 0

:fail
echo.
echo Something failed. Copy the error text above and send it to the team.
pause
exit /b 1

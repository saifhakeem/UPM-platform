@echo off
title Community Voice - keep this window open
cd /d "%~dp0"
echo Starting the platform... the browser will open in a few seconds.
echo To stop the platform, close this window.
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8000/"
REM Update the database when a new version needs it. A copy is kept first.
if exist db.sqlite3 if not exist db-before-areas.sqlite3 copy /y db.sqlite3 db-before-areas.sqlite3 >nul
python manage.py migrate --noinput
python manage.py runserver
pause

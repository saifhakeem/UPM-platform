@echo off
title Community Voice - keep this window open
cd /d "%~dp0"
echo Starting the platform... the browser will open in a few seconds.
echo To stop the platform, close this window.
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8000/"
python manage.py runserver
pause

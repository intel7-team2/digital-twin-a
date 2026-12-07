@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
py -3 -X utf8 -B "%~dp0team_final.py" %*
if errorlevel 1 pause

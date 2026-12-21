@echo off
cd /d "%~dp0"
python merden.py build %*
exit /b %errorlevel%

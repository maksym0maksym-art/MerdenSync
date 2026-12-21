@echo off
cd /d "%~dp0"
python merden.py install %*
if errorlevel 1 (
    echo Install did not complete. See README.md.
    exit /b 1
)
python merden.py doctor
exit /b %errorlevel%

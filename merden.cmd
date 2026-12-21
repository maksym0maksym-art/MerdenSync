@echo off
python "%~dp0tools\merden.py" %*
exit /b %errorlevel%

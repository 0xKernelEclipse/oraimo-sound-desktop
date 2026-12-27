@echo off
rem Launch the SpaceBuds control panel. Pass a COM port to override auto-detection:
rem   run.bat COM4
cd /d "%~dp0"
python server.py %*
if errorlevel 1 pause

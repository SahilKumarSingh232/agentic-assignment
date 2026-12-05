@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Campus-Helpdesk.ps1"
if errorlevel 1 pause

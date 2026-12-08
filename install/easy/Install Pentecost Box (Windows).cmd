@echo off
rem Double-click this file to install Pentecost Box. It runs install.ps1 next to it (no administrator rights needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
pause

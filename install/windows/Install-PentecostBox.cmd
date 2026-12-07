@echo off
rem Pentecost Box - double-click to install. Asks Windows for permission once, then does the rest.
setlocal
set "HERE=%~dp0"
if exist "%HERE%install\windows\install.ps1" (set "PS1=%HERE%install\windows\install.ps1") else (set "PS1=%HERE%install.ps1")
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','\"%PS1%\"','-Drive','\"%HERE%\"'"
endlocal
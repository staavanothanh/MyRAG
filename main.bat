@echo off
setlocal
title MyRAG Local Server
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0main.ps1" %*
endlocal

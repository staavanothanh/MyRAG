@echo off
chcp 65001 >nul
setlocal
title MyRAG - Tro ly tra cuu tai lieu cuc bo
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_myrag.ps1" %*
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [MyRAG] Da xay ra loi khi khoi dong. Nhan phim bat ky de dong...
    pause >nul
)
endlocal

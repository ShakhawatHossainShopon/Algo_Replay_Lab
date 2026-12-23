@echo off
title Algo Replay Lab Launcher
echo ======================================================
echo   ALGO REPLAY LAB - Local VPS Algo Historical Replay
echo ======================================================

:: Ensure XAMPP Apache is running (non-blocking)
tasklist /FI "IMAGENAME eq httpd.exe" 2>NUL | find /I /N "httpd.exe">NUL
if "%ERRORLEVEL%"=="1" (
    echo Starting XAMPP Apache...
    start "" /B "C:\xampp\apache\bin\httpd.exe"
) else (
    echo XAMPP Apache is already running.
)

:: Start Python Replay Algo Engine (Port 8001) in a separate window
echo Starting Algo Replay Lab Python Engine (127.0.0.1:8001)...
start "Algo Replay Lab Backend" cmd /k "cd /d C:\xampp\htdocs\Algo_Replay_Lab\backend && python main.py"

:: Wait briefly then open Frontend in default browser
timeout /t 3 /nobreak >NUL
echo Opening http://localhost/Algo_Replay_Lab/ ...
start "" "http://localhost/Algo_Replay_Lab/"
exit

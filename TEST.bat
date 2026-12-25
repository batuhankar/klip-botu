@echo off
chcp 65001 >nul
if not exist "%USERPROFILE%\.klip-botu\Scripts\python.exe" call "%~dp0ILK-BUNU-CALISTIR.bat" sessiz || exit /b 1
if "%1"=="mikrofonlar" ("%USERPROFILE%\.klip-botu\Scripts\python.exe" "%~dp0bot.py" --mikrofonlar) else ("%USERPROFILE%\.klip-botu\Scripts\python.exe" "%~dp0bot.py" --test)
pause

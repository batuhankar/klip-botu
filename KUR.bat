@echo off
rem Sanal ortam kisa bir yolda durur: uzun klasor yollarinda ses kutuphanesi acilmiyor.
setlocal
set "PYTHONUTF8=1"
set "ORTAM=%USERPROFILE%\.klip-botu"
set "KONTROL=import sys; sys.exit(not (3,12) <= sys.version_info[:2] <= (3,14))"
if exist "%ORTAM%\Scripts\python.exe" goto paketler
call :dene "%LOCALAPPDATA%\Microsoft\WindowsApps\python3.12.exe" && goto paketler
call :dene py -3.12 && goto paketler
call :dene py -3.13 && goto paketler
call :dene py -3.14 && goto paketler
call :dene python && goto paketler
echo Python 3.12, 3.13 veya 3.14 gerekli: https://www.python.org/downloads/
goto hata
:paketler
"%ORTAM%\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: -r "%~dp0gereksinimler.txt" || goto hata
"%ORTAM%\Scripts\python.exe" "%~dp0model_indir.py" || goto hata
copy /y "%~dp0gereksinimler.txt" "%ORTAM%\gereksinimler.txt" >nul
echo Kurulum tamam.
exit /b 0
:hata
echo Kurulum basarisiz.
pause
exit /b 1

:dene
%* -c "%KONTROL%" >nul 2>nul || exit /b 1
%* -m venv "%ORTAM%"
exit /b %errorlevel%

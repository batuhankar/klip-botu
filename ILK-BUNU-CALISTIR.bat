@echo off
rem Python yoksa indirir, paketleri ve ses modellerini kurar. Tekrar calistirmak zararsizdir.
setlocal
title Klip Botu kurulumu
set "PYTHONUTF8=1"
rem Bu klasorler kisa yolda durur: uzun klasor yollarinda ses kutuphanesi acilmiyor.
set "ORTAM=%USERPROFILE%\.klip-botu"
set "PYEV=%USERPROFILE%\.klip-botu-python"
set "PYADRES=https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
set "PYOZET=51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da"
set "KONTROL=import sys, venv, tkinter; sys.exit(not (3,12) <= sys.version_info[:2] <= (3,14))"

echo [1/3] Python hazirlaniyor...
"%ORTAM%\Scripts\python.exe" -c "%KONTROL%" >nul 2>nul && goto paketler
call :dene "%PYEV%\python\python.exe" && goto paketler
call :dene "%LOCALAPPDATA%\Microsoft\WindowsApps\python3.12.exe" && goto paketler
call :dene py -3.12 && goto paketler
call :dene py -3.13 && goto paketler
call :dene py -3.14 && goto paketler
call :dene python && goto paketler

echo Python bulunamadi, indiriliyor (yaklasik 21 MB)...
if not exist "%PYEV%" mkdir "%PYEV%"
"%SystemRoot%\System32\curl.exe" -fL --retry 3 -o "%PYEV%\python.tar.gz" "%PYADRES%" || goto hata
"%SystemRoot%\System32\certutil.exe" -hashfile "%PYEV%\python.tar.gz" SHA256 | "%SystemRoot%\System32\findstr.exe" /i /c:"%PYOZET%" >nul
if errorlevel 1 (
  echo Inen Python dosyasi beklenenden farkli, kurulum durduruldu.
  del "%PYEV%\python.tar.gz"
  goto hata
)
"%SystemRoot%\System32\tar.exe" -xf "%PYEV%\python.tar.gz" -C "%PYEV%" || goto hata
del "%PYEV%\python.tar.gz"
call :dene "%PYEV%\python\python.exe" || goto hata

:paketler
echo [2/3] Paketler kuruluyor...
"%ORTAM%\Scripts\python.exe" -m pip install -q --disable-pip-version-check --only-binary=:all: -r "%~dp0gereksinimler.txt" || goto hata
echo [3/3] Ses modelleri hazirlaniyor (ilk seferde yaklasik 40 MB)...
"%ORTAM%\Scripts\python.exe" "%~dp0model_indir.py" || goto hata
copy /y "%~dp0gereksinimler.txt" "%ORTAM%\gereksinimler.txt" >nul
echo.
echo Kurulum tamam. Bundan sonra BASLAT.bat ile ac.
if not "%~1"=="sessiz" pause
exit /b 0

:hata
echo.
echo Kurulum basarisiz. Internet baglantini kontrol edip tekrar dene.
pause
exit /b 1

:dene
%* -c "%KONTROL%" >nul 2>nul || exit /b 1
%* -m venv --clear "%ORTAM%"
exit /b %errorlevel%

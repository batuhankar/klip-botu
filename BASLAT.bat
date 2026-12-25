@echo off
chcp 65001 >nul
if not exist "%USERPROFILE%\.klip-botu\Scripts\pythonw.exe" goto kur
if not exist "%~dp0modeller\yamnet.tflite" goto kur
if not exist "%~dp0modeller\vosk-model-small-tr-0.3\final.mdl" goto kur
goto ac
:kur
call "%~dp0KUR.bat" || exit /b 1
:ac
start "" "%USERPROFILE%\.klip-botu\Scripts\pythonw.exe" "%~dp0gui.py"

@echo off
rem Build the custom firmware -> release\fw.bin   (double-click this file)
rem The work is done by tools\build.py: input checks, compile with progress bar, pack.
rem Needs: Python 3, input\backup.bin (your board's factory dump), input\tones\*.msbc.
rem Bluetooth name, volumes, battery: CUSTOM_* in
rem   sdk\apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h
rem Keep this folder in a path WITHOUT spaces. Unplug the module before building.
rem The window stays open at the end (press a key). Set NOPAUSE=1 to skip that, e.g. in scripts.
setlocal
title JieLi Firmware Builder
cd /d "%~dp0"
set RC=1
where python >nul 2>&1 || (echo. & echo  Python not found. Install Python 3 from python.org and tick "Add python.exe to PATH". & goto :end)
python "%~dp0tools\build.py"
set RC=%ERRORLEVEL%
:end
echo.
if not defined NOPAUSE pause
exit /b %RC%

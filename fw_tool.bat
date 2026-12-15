@echo off
rem JieLi Flash Tool - easy menu for flashing the module (uses flasher\uboot_tool underneath)
rem Needs admin rights to talk to the USB "UBOOT" disk; asks for them automatically.
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
title JieLi Flash Tool
cd /d "%~dp0flasher"
python jl_flasher.py
if errorlevel 1 pause

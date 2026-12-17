@echo off
cd /d "%~dp0"
rem Runs DmPOS from source without building an .exe, to try code changes before a build.
if not exist .venv ( echo Run build.bat once first to set up .venv & pause & exit /b 1 )
start "" .venv\Scripts\pythonw app\main.py

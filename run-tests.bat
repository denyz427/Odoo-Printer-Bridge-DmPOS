@echo off
cd /d "%~dp0"
if not exist .venv ( echo Run build.bat once first & pause & exit /b 1 )
.venv\Scripts\python tests\test_runner.py
.venv\Scripts\python tests\test_security.py
.venv\Scripts\python tests\test_text.py
.venv\Scripts\python tests\test_dotmatrix.py
.venv\Scripts\python tests\test_printer_windows.py
.venv\Scripts\python tests\test_connection.py
.venv\Scripts\python tests\test_package.py
.venv\Scripts\python tests\test_instance.py
.venv\Scripts\python tests\test_logo_laser.py
pause

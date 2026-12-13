@echo off
rem Double-click this file to start WoW Fish YOLO.
rem The first time it sets itself up, which takes a few minutes.
setlocal
title WoW Fish YOLO
cd /d "%~dp0"

rem Prefer a Python that is known to work: 3.11 to 3.14. Failing that, try a newer one rather than give up.
set "PY="
for %%L in (14 99) do for %%C in ("py -3.13" "py -3.12" "py -3.11" "py -3.14" "python" "python3" "py -3") do if not defined PY call :try %%L %%~C
if not defined PY goto nopython

rem Set up what it needs, or update it. A set-up that works is kept until a new one has been checked.
call %PY% -m fishbot.install
if errorlevel 1 goto failed

".venv\Scripts\python.exe" bot.py %*
if errorlevel 1 pause
exit /b

rem Is this Python 64-bit and between 3.11 and 3.<first argument>? If so, use it.
rem "call" is needed because some set-ups provide Python through a small .bat file.
:try
call %2 %3 -c "import sys; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, %1) and sys.maxsize > 2**32))" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=%2 %3"
exit /b 0

:nopython
echo.
echo WoW Fish YOLO needs Python 3.13, which is free.
echo   1. Get Python 3.13 (64-bit) from https://www.python.org/downloads/
echo   2. In its installer, tick "Add python.exe to PATH".
echo   3. Double-click this file again.
echo.
pause
exit /b 1

:failed
echo.
echo More help: docs\install.md
echo.
pause
exit /b 1

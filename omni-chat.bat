@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
set "PY="
set "PYARG="

if exist "%ROOT%.venv\Scripts\python.exe" set "PY=%ROOT%.venv\Scripts\python.exe"

if not defined PY (
  where py >nul 2>nul
  if not errorlevel 1 (
    set "PY=py"
    set "PYARG=-3"
  )
)
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [omni] 找不到 Python：请先安装 Python 3.11+，或运行 omni-setup.bat。
  set "CODE=1"
  goto :done
)

set "PYTHONUTF8=1"
if defined PYTHONPATH (
  set "PYTHONPATH=%ROOT%;%PYTHONPATH%"
) else (
  set "PYTHONPATH=%ROOT%"
)

"%PY%" %PYARG% -m omni %* chat
set "CODE=%ERRORLEVEL%"

:done
if not "%OMNI_NO_PAUSE%"=="1" call :maybe_pause
exit /b %CODE%

:maybe_pause
echo %cmdcmdline% | find /i "%~nx0" >nul
if not errorlevel 1 pause
exit /b 0
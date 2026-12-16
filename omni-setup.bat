@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
set "VENV=%ROOT%.venv"
set "VENVPY=%VENV%\Scripts\python.exe"

if exist "%VENVPY%" goto :install

set "BASE="
set "BASEARG="
where py >nul 2>nul
if not errorlevel 1 (
  set "BASE=py"
  set "BASEARG=-3"
) else (
  where python >nul 2>nul
  if not errorlevel 1 set "BASE=python"
)
if not defined BASE (
  echo [omni] 找不到 Python：请先安装 Python 3.11+。
  set "CODE=1"
  goto :done
)

echo [omni] 创建虚拟环境：%VENV%
"%BASE%" %BASEARG% -m venv "%VENV%"
if errorlevel 1 goto :venv_failed
goto :install

:venv_failed
set "CODE=1"
goto :done

:install
pushd "%ROOT%"
"%VENVPY%" -m pip install -e ".[tui]"
set "CODE=%ERRORLEVEL%"
popd
if "%CODE%"=="0" echo [omni] 安装完成。试着运行 omni.bat config

:done
if not "%OMNI_NO_PAUSE%"=="1" call :maybe_pause
exit /b %CODE%

:maybe_pause
echo %cmdcmdline% | find /i "%~nx0" >nul
if not errorlevel 1 pause
exit /b 0
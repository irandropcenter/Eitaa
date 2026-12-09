@echo off
chcp 65001 >nul
title E2T (menu-ye matni)
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set E2T_PROFILE=%~dp0browser_profile
set PY=
where py >nul 2>nul && (set PY=py -3) || (where python >nul 2>nul && (set PY=python))
if "%PY%"=="" goto nopython
%PY% -c "import playwright, bs4, jdatetime" >nul 2>nul || %PY% -m pip install -r requirements.txt
%PY% -m e2t --cli
pause
exit /b 0

:nopython
echo [X] Python peyda nashod! Az python.org nasb kon (Add to PATH!).
pause
exit /b 1

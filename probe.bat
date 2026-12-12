@echo off
setlocal
chcp 65001 >nul
title E2T - Probe Browser
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

set PY=
where py >nul 2>nul && (set PY=py -3) || (where python >nul 2>nul && (set PY=python))
if "%PY%"=="" (
  echo [X] Python peyda nashod.
  pause
  exit /b 1
)

%PY% probe.py
if errorlevel 1 echo.
echo [code=%errorlevel%]
pause

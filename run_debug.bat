@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title E2T - Debug (in payamha ra bekhanid)
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set E2T_PROFILE=%~dp0browser_profile

set PY=
where py >nul 2>nul && (set PY=py -3) || (where python >nul 2>nul && (set PY=python))

echo ==========================================
echo  E2T Debug - masir ejra: %cd%
echo ==========================================
echo.

if "!PY!"=="" (
  echo [X] Python peyda NASHOD! az python.org nasb konid.
  echo.
  pause
  exit /b 1
)

echo [1] Python:
%PY% --version 2>&1
echo.

echo [2] Kitty-khane-ha:
%PY% -c "import playwright, bs4, jdatetime" >nul 2>nul || (
  echo    namojob ast - NASB KHODKAR ejra mishavad (internet lazem ast)...
  echo.
  %PY% -m pip install --upgrade pip 2>&1
  %PY% -m pip install -r requirements.txt 2>&1
  echo.
)
%PY% -c "import playwright, bs4, jdatetime; print('   OK: hame ketabkhane-ha sabt shodan')" 2>&1
echo.

echo [3] Shoro-ye panel (khat-e khata haminja namayesh dade misherad):
echo -----------------------------------------
%PY% -m e2t 2>&1
echo -----------------------------------------
echo.
echo [code=%errorlevel%]
echo Agar error "No module named" dad, dobare in file ra ejra konid.
echo Agar chi digari dad, in payam ra bekhanid ya befrestid.
pause

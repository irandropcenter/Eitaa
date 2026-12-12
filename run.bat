@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title E2T - Eitaa to Telegram / Bale / Rubika
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set E2T_PROFILE=%~dp0browser_profile

rem --- find python ---
set PY=
where py >nul 2>nul && (set PY=py -3) || (where python >nul 2>nul && (set PY=python))
if "!PY!"=="" goto nopython

rem --- install deps on first run ---
%PY% -c "import playwright, bs4, jdatetime" >nul 2>nul || (
  echo.
  echo [setup] nasb khodkar-e ketabkhane-ha (faghat bar-e avval) ...
  %PY% -m pip install --upgrade pip >nul 2>nul
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 goto pipfail
)

rem --- open the GUI panel ---
%PY% -m e2t
if errorlevel 1 (
  echo.
  echo [!] Panel baz nashod. Khat-e khata dar bala mandid.
  echo     Ghabl az bandan, in payam ra bekhanid ya run_debug.bat ra ejra konid.
  echo.
  pause
)
exit /b 0

:nopython
echo.
echo [X] Python peyda nashod!
echo     Lotfan ghabl az ejra, Python ra az https://www.python.org/downloads/
echo     nasb konid ( dar vaghfe-e nasb, gozine-ye "Add python.exe to PATH" ra tick bezanid )
echo.
pause
exit /b 1

:pipfail
echo.
echo [X] nasb ketabkhane-ha namovafagh bood. Internet ra check konid va dobare ejra konid.
echo     Ya dasti: %PY% -m pip install -r requirements.txt
echo.
pause
exit /b 1

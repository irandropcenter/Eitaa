@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title E2T - Fix and Run (hamah chiz ra check mikonad)
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set LOG=%cd%\fix_log.txt

echo ===== E2T FIX  %date% %time% ===== > "%LOG%"
echo cwd=%cd% >> "%LOG%"
echo. >> "%LOG%"

echo [1] check-e sakhteman (bouye file-ha)...
echo --- list-e in pooshe --- >> "%LOG%"
dir /b >> "%LOG%"
if not exist "e2t\__main__.py" goto nostruct
if exist "e2t\e2t" goto nested
echo    OK: baste-ha-ye e2t hast. >> "%LOG%"
goto struct_ok
:nostruct
echo [X] e2t\__main__.py POYDA NASHOD!
echo     Yani: file-ha estekhraj NASHODE-yan ya masir ghalat ast.
echo     masir-e ejra: %cd%
echo [X] e2t package nist >> "%LOG%"
goto fail
:nested
echo [X] pooshe-ye TAKRARI e2t\e2t hast - zip dar pooshe-ye ghalat estekhraj shode!
echo [X] nested e2t\e2t found >> "%LOG%"
goto fail
:struct_ok

echo [2] pak-kardan-e cache-ha...
for /d /r %%D in (__pycache__) do rd /s /q "%%D" 2>nul
echo    done. >> "%LOG%"

set PY=
where py >nul 2>nul && (set PY=py -3) || (where python >nul 2>nul && (set PY=python))
if "!PY!"=="" goto nopy
echo [3] python: !PY!
echo python cmd=!PY! >> "%LOG%"
!PY! --version >> "%LOG%" 2>&1
goto py_ok
:nopy
echo [X] Python peyda NASHOD!
echo python missing >> "%LOG%"
goto fail
:py_ok

echo [4] check-e core.py (hamin moshkel-e ghabli)...
!PY! -c "import sys; sys.path.insert(0,'.'); from e2t.core import Pipeline; Pipeline({}); print('core: OK - jadid va salem')" >> "%LOG%" 2>&1
set EC=!errorlevel!
echo core-check exit=!EC! >> "%LOG%"
if !EC! GEQ 1 echo [X] core check FAILED - core.py khare ast >> "%LOG%"
if !EC! LSS 1 echo    OK: core.py salem ast. >> "%LOG%"
if !EC! GEQ 1 echo [X] core.py GHADIMI ya KHARAB AST! e2t\core.py-ye jadid ra jaygozin konid.

echo [5] nasb-e khodkar-e ketabkhane-ha...
!PY! -m pip install --upgrade pip >> "%LOG%" 2>&1
!PY! -m pip install -r requirements.txt >> "%LOG%" 2>&1
!PY! -c "import playwright, bs4, jdatetime; print('deps: OK')" >> "%LOG%" 2>&1
set EC=!errorlevel!
echo deps-check exit=!EC! >> "%LOG%"
if !EC! GEQ 1 echo [X] pip FAILED - net ya pip
if !EC! GEQ 1 echo [X] pip FAILED >> "%LOG%"
if !EC! LSS 1 echo    OK: ketabkhane-ha tamam. >> "%LOG%"

echo [6] shoro-ye panel... (khoroji tamam dar fix_log.txt)
echo ===== PANEL START ===== >> "%LOG%"
!PY! -m e2t >> "%LOG%" 2>&1
set RC=!errorlevel!
echo ===== PANEL END code=!RC! ===== >> "%LOG%"

echo.
echo ================== AKHARIN Khat-haye LOG ==================
type "%LOG%"
echo ============================================================
echo.
echo Agar panel baz nashod ya khara'i didid, in dosie ra befrestid:
echo   %LOG%
pause
goto :eof

:fail
echo.
echo ================== LOG =================
type "%LOG%"
echo ========================================
echo.
pause
exit /b 1

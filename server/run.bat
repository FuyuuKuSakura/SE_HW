@echo off
@rem ChuanChuan campus marketplace - Windows one-click launcher.
@rem Normal start never resets an existing database. Use --reset / reset explicitly.
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "RESET=0"
set "RELOAD=0"
set "NO_BROWSER=0"
set "SETUP_ONLY=0"
set "PREPARE_ONLY=0"
if not defined PORT set "PORT=8000"
if not defined ZZ_DB set "ZZ_DB=%~dp0zzj.db"
if /i "%CC_NO_BROWSER%"=="1" set "NO_BROWSER=1"
if /i "%CC_RELOAD%"=="1" set "RELOAD=1"

:parse_args
if "%~1"=="" goto args_done
if /i "%~1"=="--help" goto usage
if /i "%~1"=="-h" goto usage
if /i "%~1"=="--reset" ( set "RESET=1" & shift & goto parse_args )
if /i "%~1"=="reset" ( set "RESET=1" & shift & goto parse_args )
if /i "%~1"=="--reload" ( set "RELOAD=1" & shift & goto parse_args )
if /i "%~1"=="--no-browser" ( set "NO_BROWSER=1" & shift & goto parse_args )
if /i "%~1"=="--setup-only" ( set "SETUP_ONLY=1" & shift & goto parse_args )
if /i "%~1"=="--prepare-only" ( set "PREPARE_ONLY=1" & shift & goto parse_args )
if /i "%~1"=="--port" (
  if "%~2"=="" goto bad_port
  set "PORT=%~2"
  shift
  shift
  goto parse_args
)
echo [ERROR] Unknown option.
goto usage_error

:args_done
echo !PORT!| findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 goto bad_port
set /a "PORT_NUM=!PORT!" >nul 2>&1
if errorlevel 1 goto bad_port
if !PORT_NUM! LSS 1 goto bad_port
if !PORT_NUM! GTR 65535 goto bad_port
set "PORT=!PORT_NUM!"

echo [1/4] Looking for Python 3.10+ ...
set "PYEXE="
py -3.10 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PYEXE=py -3.10"
if not defined PYEXE (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYEXE=py -3"
)
if not defined PYEXE (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
  echo [ERROR] Python 3.10+ was not found.
  echo         Install it from https://www.python.org/downloads/
  exit /b 1
)

set "VENV=%~dp0.venv"
set "VPY=%VENV%\Scripts\python.exe"
if not exist "%VPY%" (
  echo        Creating virtualenv: %VENV%
  !PYEXE! -m venv "%VENV%"
  if errorlevel 1 (
    echo [ERROR] Failed to create virtualenv.
    exit /b 1
  )
)
"%VPY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] The existing virtualenv uses Python below 3.10.
  echo         Remove "%VENV%" and run this script again.
  exit /b 1
)

set "STAMP=%VENV%\.requirements.sha256"
set "HASH_TMP=%VENV%\.requirements.hash.tmp"
"%VPY%" -c "import hashlib; print(hashlib.sha256(open(r'%~dp0requirements.txt', 'rb').read()).hexdigest())" > "%HASH_TMP%"
if errorlevel 1 (
  echo [ERROR] Cannot read requirements.txt.
  exit /b 1
)
set /p REQ_HASH=<"%HASH_TMP%"
del "%HASH_TMP%" >nul 2>&1
set "INSTALLED_HASH="
if exist "%STAMP%" set /p INSTALLED_HASH=<"%STAMP%"

if /i "!INSTALLED_HASH!"=="!REQ_HASH!" (
  echo [2/4] Dependencies are up to date.
) else (
  echo [2/4] Installing pinned dependencies ...
  "%VPY%" -m pip install --disable-pip-version-check --no-input -r "%~dp0requirements.txt"
  if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    exit /b 1
  )
  > "%STAMP%" echo !REQ_HASH!
)

if "!SETUP_ONLY!"=="1" (
  echo [DONE] Environment ready: %VPY%
  exit /b 0
)

for %%D in ("%ZZ_DB%") do (
  if not exist "%%~dpD" mkdir "%%~dpD" >nul 2>&1
)

echo [3/4] Database: %ZZ_DB%
if "!RESET!"=="1" (
  echo        Explicit rebuild requested by --reset. Existing data will be cleared.
  set "SEED_NEEDED=1"
) else (
  set "DB_STATE_TMP=%VENV%\.db_state.tmp"
  "%VPY%" -c "from app.db import is_empty; print('EMPTY' if is_empty() else 'READY')" > "!DB_STATE_TMP!"
  if errorlevel 1 (
    echo [ERROR] Cannot inspect the database.
    exit /b 1
  )
  set /p DB_STATE=<"!DB_STATE_TMP!"
  del "!DB_STATE_TMP!" >nul 2>&1
  set "SEED_NEEDED=0"
  if /i "!DB_STATE!"=="EMPTY" set "SEED_NEEDED=1"
)

if "!SEED_NEEDED!"=="1" (
  "%VPY%" -X utf8 seed.py
  if errorlevel 1 (
    echo [ERROR] Seeding failed.
    exit /b 1
  )
) else (
  echo        Existing data preserved. Use --reset to rebuild.
)

if "!PREPARE_ONLY!"=="1" (
  echo [DONE] Database ready; server was not started.
  exit /b 0
)

echo [4/4] Starting http://127.0.0.1:!PORT!/app
echo        API docs: http://127.0.0.1:!PORT!/docs
if "!NO_BROWSER!"=="0" start "" "http://127.0.0.1:!PORT!/app"

if "!RELOAD!"=="1" (
  "%VPY%" -m uvicorn main:app --host 127.0.0.1 --port !PORT! --reload
) else (
  "%VPY%" -m uvicorn main:app --host 127.0.0.1 --port !PORT!
)
exit /b !ERRORLEVEL!

:bad_port
echo [ERROR] --port needs a numeric value between 1 and 65535.
exit /b 2

:usage
echo.
echo ChuanChuan campus marketplace - one-click launcher
echo.
echo Usage: run.bat [options]
echo.
echo   --reset / reset      rebuild demo database (destructive)
echo   --port N             listen on port N (default: 8000)
echo   --reload             enable code reload (default: off)
echo   --no-browser         do not open a browser
echo   --setup-only         create virtualenv and install dependencies only
echo   --prepare-only       prepare database and exit without starting server
echo   -h, --help           show this help
echo.
echo Environment:
echo   ZZ_DB                database path (default: server\zzj.db)
echo   PORT                 listen port (default: 8000)
echo.
echo A normal start never resets an existing database.
exit /b 0

:usage_error
echo.
echo Run "run.bat --help" for usage.
exit /b 2

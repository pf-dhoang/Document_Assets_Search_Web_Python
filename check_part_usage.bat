@echo off
setlocal
if not defined PYTHON_EXE if exist "C:\Program Files\Python313\python.exe" (
    set "PYTHON_EXE=C:\Program Files\Python313\python.exe"
)
if not defined PYTHON_EXE if exist "C:\FWTools\WinPython-202103\python-3.9.5.amd64\python.exe" (
    set "PYTHON_EXE=C:\FWTools\WinPython-202103\python-3.9.5.amd64\python.exe"
)
if not defined PYTHON_EXE (
    echo Set PYTHON_EXE to a Python 3.9+ installation with oracledb, psycopg2-binary, python-dotenv and openpyxl. 1>&2
    exit /b 1
)
pushd "%~dp0" || exit /b 1
"%PYTHON_EXE%" -B "%~dp0check_part_usage.py" %*
set "RUN_RESULT=%ERRORLEVEL%"
popd
if "%~1"=="" pause
exit /b %RUN_RESULT%

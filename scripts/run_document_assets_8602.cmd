@echo off
setlocal
set "APP=D:\MXApps\Document_Assets_Search_Web_Python"
cd /d "%APP%" || exit /b 1
if not defined DOCUMENT_ASSETS_ENV_FILE set "DOCUMENT_ASSETS_ENV_FILE=%APP%\.env"
if not exist "%LOCALAPPDATA%\DocumentAssetsSearch" mkdir "%LOCALAPPDATA%\DocumentAssetsSearch"
"%APP%\.venv\Scripts\python.exe" -m streamlit run "%APP%\app.py" ^
 --server.address=127.0.0.1 ^
 --server.port=8602 ^
 --server.baseUrlPath=documentassets ^
 --server.headless=true ^
 >> "%LOCALAPPDATA%\DocumentAssetsSearch\server.log" 2>&1
exit /b %ERRORLEVEL%

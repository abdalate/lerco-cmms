@echo off
setlocal
for %%I in ("%~dp0..\..") do set "PROJECT_ROOT=%%~fI"
cd /d "%PROJECT_ROOT%"
set "CMMS_DB_PATH=%PROJECT_ROOT%\cmms_uat.db"
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
endlocal

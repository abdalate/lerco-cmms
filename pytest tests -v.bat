
@echo off
setlocal

echo ========================================
echo LERCO CMMS - Compilation Check
echo ========================================

python -m compileall -q . > compile_results.txt 2>&1

if errorlevel 1 (
    echo Compilation: FAILED
    type compile_results.txt
    (
        echo LERCO CMMS TEST RESULTS
        echo Compilation: FAILED
        type compile_results.txt
    ) | clip
    pause
    exit /b 1
)

echo Compilation: PASSED

echo.
echo ========================================
echo LERCO CMMS - Pytest
echo ========================================

python -m pytest -q --tb=short > test_results.txt 2>&1
set "TEST_RESULT=%errorlevel%"

if "%TEST_RESULT%"=="0" (
    echo Pytest: PASSED
    (
        echo LERCO CMMS TEST RESULTS
        echo ========================
        echo Compilation: PASSED
        echo Pytest: PASSED
        echo.
        findstr /I /C:" passed" /C:" warnings" /C:" skipped" test_results.txt
    ) | clip
) else (
    echo Pytest: FAILED
    type test_results.txt
    (
        echo LERCO CMMS TEST RESULTS
        echo ========================
        echo Compilation: PASSED
        echo Pytest: FAILED
        echo.
        type test_results.txt
    ) | clip
)

echo.
echo ========================================
echo Results copied to Clipboard.
echo Press Ctrl+V in ChatGPT.
echo ========================================

pause
endlocal

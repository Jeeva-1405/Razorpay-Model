@echo off
echo ===================================================
echo   Diagnosing GEMINI_API_KEY and Audit Log
echo ===================================================
echo.
echo 1. Checking if GEMINI_API_KEY is visible to this terminal session:
echo Current value of %%GEMINI_API_KEY%%:
echo %GEMINI_API_KEY%
echo.
echo 2. Running Python audit log diagnostic parser:
python src/diagnose.py
echo.
pause

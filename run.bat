@echo off
setlocal enabledelayedexpansion

echo ===================================================
echo   AI Finance Controller - Reconciliation Pipeline
echo ===================================================
echo.

:: 1. Check for Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in your PATH.
    echo Please install Python and try again.
    pause
    exit /b 1
)

:: 2. Detect and activate virtual environment if it exists
set "VENV_PATH="
if exist venv\Scripts\activate.bat (
    set "VENV_PATH=venv\Scripts\activate.bat"
) else if exist .venv\Scripts\activate.bat (
    set "VENV_PATH=.venv\Scripts\activate.bat"
) else if exist env\Scripts\activate.bat (
    set "VENV_PATH=env\Scripts\activate.bat"
)

if not "%VENV_PATH%"=="" (
    echo [INFO] Activating virtual environment using %VENV_PATH%...
    call "%VENV_PATH%"
)
echo.

:: 3. Load GEMINI_API_KEY from .env if it exists
if exist .env (
    echo [INFO] Loading environment variables from .env...
    for /f "usebackq tokens=1,* delims==" %%i in (".env") do (
        set "key=%%i"
        set "val=%%j"
        :: Strip any surrounding quotes from value
        for /f "tokens=*" %%a in ("!val!") do set "val=%%~a"
        if "!key!"=="GEMINI_API_KEY" (
            set "GEMINI_API_KEY=!val!"
        )
    )
)

:: 4. Prompt for GEMINI_API_KEY if not set
if "%GEMINI_API_KEY%"=="" (
    echo [WARNING] GEMINI_API_KEY is not set.
    echo You can get a free API key from: https://aistudio.google.com/
    echo.
    set /p GEMINI_API_KEY="Enter GEMINI_API_KEY (or press Enter to run with heuristic fallback): "
)

if "%GEMINI_API_KEY%"=="" (
    echo [INFO] No API key provided. Pipeline will fall back to the deterministic heuristic scorer.
) else (
    echo [INFO] API key configured. Running with Gemini LLM adjudication.
    set "GEMINI_API_KEY=%GEMINI_API_KEY%"
)
echo.

:: 5. Install/verify requirements
echo [INFO] Verifying requirements.txt...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [WARNING] Failed to verify/install requirements. Attempting to run anyway...
)
echo.

:: 6. Run generation script
echo [INFO] Step 1/3: Generating transaction data...
python src/generate_data.py
if %errorlevel% neq 0 (
    echo [ERROR] Data generation failed.
    pause
    exit /b %errorlevel%
)
echo.

:: 7. Run reconciliation script
echo [INFO] Step 2/3: Running reconciliation pipeline...
python src/reconcile.py
if %errorlevel% neq 0 (
    echo [ERROR] Reconciliation failed.
    pause
    exit /b %errorlevel%
)
echo.

:: 8. Run evaluation script
echo [INFO] Step 3/3: Evaluating results against ground truth...
python src/evaluate.py
if %errorlevel% neq 0 (
    echo [ERROR] Evaluation failed.
    pause
    exit /b %errorlevel%
)
echo.

echo ===================================================
echo   Reconciliation Process Complete!
echo ===================================================
pause

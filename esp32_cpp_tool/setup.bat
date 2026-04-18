@echo off
REM Setup script for creating Python virtual environment and installing requirements

echo Creating Python virtual environment...
python -m venv .venv

if not exist ".venv\Scripts\activate.bat" (
    echo ERROR: Failed to create virtual environment
    echo Please ensure Python is installed and available in PATH
    exit /b 1
)

echo Activating virtual environment...
call .venv\Scripts\activate.bat

if not exist "host\requirements.txt" (
    echo ERROR: host\requirements.txt not found
    exit /b 1
)

echo Installing requirements from host\requirements.txt...
pip install -r host\requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install requirements
    exit /b 1
)

echo.
echo Setup complete! To activate the virtual environment in future sessions:
echo   PowerShell:      .venv\Scripts\Activate.ps1
echo   Command Prompt:  .venv\Scripts\activate.bat
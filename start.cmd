@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONPATH=%CD%\src"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv || goto failed
    ) else (
        py -3 -m venv .venv || goto failed
    )
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 'CyanHorn requires Python 3.11 or later.')" || goto failed
".venv\Scripts\python.exe" -c "import flask, openai, dotenv, pydantic, tree_sitter, tree_sitter_c" 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -c "import sys, sysconfig, pathlib; sys.exit(0 if sys.implementation.cache_tag == 'cpython-314' and sysconfig.get_platform() == 'win-amd64' and pathlib.Path('assets/wheels/requirements.txt').is_file() else 1)"
    if errorlevel 1 (
        ".venv\Scripts\python.exe" -m pip install -e ".[ui,c-index]" || goto failed
    ) else (
        ".venv\Scripts\python.exe" -m pip install --no-index --find-links assets\wheels --require-hashes -r assets\wheels\requirements.txt || goto failed
    )
)
if not exist "scripts\node_modules\tree-sitter-wasms\out\tree-sitter-rust.wasm" if not exist "data\cache\rust-index\tree-sitter-rust.wasm" (
    where npm >nul 2>&1 && call npm install --prefix scripts --ignore-scripts --no-audit --no-fund
)
".venv\Scripts\python.exe" scripts\run_app.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Please check the message above and README.md
if "%~1"=="" pause
exit /b 1

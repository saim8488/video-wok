@echo off
REM Run the Fuse environment verification. Pass --full for real inference + video tests.
setlocal
set "ROOT=%~dp0"
set "VENV=%ROOT%..\.venv"
set "PATH=%VENV%\Scripts;%PATH%"
REM Keep all model downloads inside fuse\ (config.py sets these too)
set "HF_HOME=%ROOT%.cache\huggingface"
set "TORCH_HOME=%ROOT%.cache\torch"
set "PYTHONUTF8=1"
cd /d "%ROOT%backend"
"%VENV%\Scripts\python.exe" check_setup.py %*

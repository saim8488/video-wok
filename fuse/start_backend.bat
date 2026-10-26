@echo off
REM Fuse backend launcher — uses video-wok's venv at ..\.venv (no activate needed)
setlocal
set "ROOT=%~dp0"
set "VENV=%ROOT%..\.venv"
set "PATH=%VENV%\Scripts;%PATH%"
REM Keep all model downloads inside fuse\ (config.py sets these too)
set "HF_HOME=%ROOT%.cache\huggingface"
set "TORCH_HOME=%ROOT%.cache\torch"
REM UTF-8 console output — emoji prints crash requests under a cp1252 console otherwise
set "PYTHONUTF8=1"
cd /d "%ROOT%backend"
"%VENV%\Scripts\python.exe" -m uvicorn main:app --reload --port 8000

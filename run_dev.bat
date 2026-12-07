@echo off
setlocal
pushd "%~dp0"
title Kacha - Run in Background

if not exist ".venv\Scripts\pythonw.exe" (
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

start "" ".venv\Scripts\pythonw.exe" main.py
popd
endlocal

@echo off
cd /d "%~dp0"
py -3 yukis_optimizer.py
if errorlevel 1 pause

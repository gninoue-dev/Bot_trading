@echo off
rem Windows : installe ce qu il faut la premiere fois, puis ouvre l interface.
cd /d "%~dp0"
chcp 65001 >nul
if not exist .venv\Scripts\goldbot.exe (
  py -3 -m venv .venv || (echo Installe Python 3.11 ou plus depuis python.org & pause & exit /b 1)
  .venv\Scripts\python -m pip install -q -e .[live] || (pause & exit /b 1)
)
.venv\Scripts\goldbot agent interface %*
pause

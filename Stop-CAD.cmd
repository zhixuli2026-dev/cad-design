@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Complete the Windows setup in README.md first.
  popd
  pause
  exit /b 1
)
set PYTHONUTF8=1
".venv\Scripts\python.exe" dev.py --stop
set "code=%ERRORLEVEL%"
popd
if not "%code%"=="0" pause
exit /b %code%

@echo off
setlocal DisableDelayedExpansion
set "ERRORLEVEL="
pushd "%~dp0" || exit /b 1

set "check_python=import sys,sysconfig; sys.exit(not (sysconfig.get_platform() == 'win-amd64' and sys.version_info >= (3, 12)))"
".venv\Scripts\python.exe" -I -c "import pip; %check_python%" >nul 2>nul && goto :use_venv
py -3 -I -c "%check_python%" >nul 2>nul && goto :use_py
py -3.12 -I -c "%check_python%" >nul 2>nul && goto :use_py312
python -I -c "%check_python%" >nul 2>nul && goto :use_python
echo Chi Rho Studio requires 64-bit Python 3.12 or newer on Windows. 1>&2
echo Install Python with pip and the Python Launcher or add Python to PATH. See docs/SOURCE_SETUP.md. 1>&2
set "status=1"
goto :done

:use_venv
".venv\Scripts\python.exe" -E packaging\source_setup.py
set "status=%errorlevel%"
goto :prepared

:use_py
py -3 -E packaging\source_setup.py
set "status=%errorlevel%"
goto :prepared

:use_py312
py -3.12 -E packaging\source_setup.py
set "status=%errorlevel%"
goto :prepared

:use_python
python -E packaging\source_setup.py
set "status=%errorlevel%"

:prepared
if not "%status%"=="0" goto :done
".venv\Scripts\python.exe" -E app.py %*
set "status=%errorlevel%"

:done
popd
exit /b %status%

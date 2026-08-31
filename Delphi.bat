@echo off
REM Double-click launcher (Windows). Needs Docker Desktop and Python on PATH.
REM Builds/starts Delphi in Docker and opens it in your browser.
REM Want a standalone Delphi.exe that does not need Python installed?
REM See launcher\README.md.
python "%~dp0launcher\launcher.py"

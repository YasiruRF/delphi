@echo off
REM Run this ON WINDOWS, with Python installed, from this launcher\ folder.
REM Produces dist\Delphi.exe - a standalone binary nobody needs Python
REM installed to run (PyInstaller bundles the interpreter in).
REM
REM Why this is a .bat someone runs once, rather than a binary already sitting
REM in the repo: PyInstaller does not cross-compile. A real Windows .exe has
REM to be built ON Windows - it cannot be produced from this project's own
REM Linux dev environment (checked: no Windows toolchain, no Wine). This
REM script is the whole of that one-time step.

pip install pyinstaller
pyinstaller --onefile --name Delphi --console launcher.py

echo.
echo Done. dist\Delphi.exe is the double-clickable launcher - copy it
echo anywhere convenient (a desktop shortcut works too), just make sure the
echo project folder is still reachable relative to where you run it from,
echo since it drives `docker compose` in this project's root.
pause

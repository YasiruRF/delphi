#!/usr/bin/env bash
# Run this ON LINUX, with Python installed, from this launcher/ folder.
# Produces dist/Delphi - a standalone binary nobody needs Python installed
# to run (PyInstaller bundles the interpreter in).
#
# Unlike the Windows .exe (build_windows_exe.bat), this one CAN be built
# right here in this project's own Linux dev environment - PyInstaller does
# not cross-compile, but it does not need to for a same-OS build. See
# docs/decisions.md ADR-021 for why the Windows binary is a separate,
# Windows-side step and this one is not.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

python3 -m pip install --user pyinstaller
python3 -m PyInstaller --onefile --name Delphi --console launcher.py

echo
echo "Done. dist/Delphi is the double-clickable/runnable launcher binary."
echo "Move it into the project's root folder (next to docker-compose.yml -"
echo "launcher.py checks for it and fails with a clear message if it's"
echo "missing) and run it exactly like Delphi.sh."

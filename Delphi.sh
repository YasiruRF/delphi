#!/usr/bin/env bash
# Double-click/run launcher (Linux/Mac). Needs Docker and Python 3 on PATH.
# Builds/starts Delphi in Docker and opens it in your browser.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
python3 launcher/launcher.py

"""Cross-platform launcher: builds/starts Delphi's Docker container and
opens the UI in the default browser.

This is the thing "double-click and it just runs" actually calls - whether
that double-click is `Delphi.bat` (Windows, needs Python on PATH),
`Delphi.sh` (Linux/Mac), or a standalone `Delphi.exe` built from this file
with PyInstaller (see `launcher/README.md` - a real Windows binary has to
be built on Windows; nothing here fakes that).

Deliberately dependency-free (stdlib only - `subprocess`, `urllib`,
`webbrowser`), same reasoning `shared/clients/retry.py` gives for not
adding a library for one HTTP call: this is the one piece of the project
that has to run before any of Delphi's own `pip install` has happened.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

if getattr(sys, "frozen", False):
    # Bundled by PyInstaller: `__file__` would resolve inside a temp
    # extraction directory, not wherever the user placed Delphi.exe. The
    # .exe is meant to be run from the project root (launcher/README.md),
    # so anchor there instead - via sys.executable, not __file__.
    REPO_ROOT = Path(sys.executable).resolve().parent
else:
    REPO_ROOT = Path(__file__).resolve().parent.parent

URL = "http://localhost:8000"
HEALTH_TIMEOUT_S = 180
POLL_INTERVAL_S = 1.5


def _pause_and_exit(code: int) -> None:
    # A double-clicked window closes instantly on Windows without this - the
    # whole point of the launcher is that the error is readable. Only when
    # stdin is a real terminal, though: run non-interactively (a script, a
    # test, a CI step) and this must not hang waiting for input nobody sends.
    if sys.stdin.isatty():
        input("\nPress Enter to close...")
    sys.exit(code)


def _fail(message: str) -> None:
    print(f"\n{message}")
    _pause_and_exit(1)


def _ensure_env_file() -> None:
    """Create .env from .env.example on first run, so docker-compose's
    env_file directive never points at a missing file."""
    env = REPO_ROOT / ".env"
    example = REPO_ROOT / ".env.example"
    if not env.is_file() and example.is_file():
        env.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        print(
            f"Created {env} from .env.example. Add your OPENROUTER_API_KEY there for "
            "AI-phrased answers - Delphi runs fine without one too (see ui/README.md)."
        )


def _compose_command() -> list[str]:
    """Prefer the modern `docker compose`; fall back to standalone
    `docker-compose` for older installs."""
    if shutil.which("docker") is None:
        _fail(
            "Docker was not found on PATH. Install Docker Desktop from "
            "https://www.docker.com/products/docker-desktop/ and try again."
        )
    probe = subprocess.run(
        ["docker", "compose", "version"], capture_output=True, cwd=REPO_ROOT
    )
    if probe.returncode == 0:
        return ["docker", "compose"]
    if shutil.which("docker-compose") is not None:
        return ["docker-compose"]
    _fail(
        "Neither 'docker compose' nor 'docker-compose' is available. "
        "Update Docker Desktop and try again."
    )
    return []  # unreachable - _fail exits the process


def _wait_until_healthy(timeout_s: int) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(URL, timeout=2) as response:
                if response.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(POLL_INTERVAL_S)
    return False


def _check_repo_root() -> None:
    if not (REPO_ROOT / "docker-compose.yml").is_file():
        _fail(
            f"No docker-compose.yml found in {REPO_ROOT}.\n"
            "Delphi.exe (or launcher.py) needs to run from the project's root "
            "folder - move it there and try again."
        )


def main() -> None:
    print("Delphi launcher starting...")
    _check_repo_root()
    _ensure_env_file()
    compose = _compose_command()

    print(
        "Building and starting the container (first run builds the image - a few "
        "minutes; later runs are fast, only rebuilding on a code change)..."
    )
    build = subprocess.run(compose + ["up", "-d", "--build"], cwd=REPO_ROOT)
    if build.returncode != 0:
        _fail("docker compose failed to start the container - see the output above.")

    print(f"Waiting for Delphi to answer at {URL}...")
    if not _wait_until_healthy(HEALTH_TIMEOUT_S):
        _fail(
            f"Delphi did not respond within {HEALTH_TIMEOUT_S}s. Check the logs with:\n"
            f"  docker compose logs -f"
        )

    print(f"Delphi is ready - opening {URL}")
    webbrowser.open(URL)
    print(
        "\nDelphi keeps running in Docker after this window closes. To stop it:\n"
        "  docker compose down\n"
        "(run from the project folder)."
    )
    _pause_and_exit(0)


if __name__ == "__main__":
    main()

# launcher/

One double-click, and Delphi is running in Docker with the browser open on
it. This folder is the "auto-launch" piece the competition demo needs -
routing/phrasing logic still lives entirely in `graph/`; this only starts
the container and opens a tab.

## What actually runs today

- **`../Delphi.bat`** (Windows) / **`../Delphi.sh`** (Linux/Mac) - double-click
  or run from a terminal. Needs Python and Docker Desktop already installed;
  everything else (building the image, waiting for the server, opening the
  browser) is automatic. This is the thing to hand a judge on any machine
  that already has Docker and Python - no build step, works immediately.
- **`launcher.py`** - the actual logic both of the above call. Creates
  `.env` from `.env.example` on first run if it is missing, runs
  `docker compose up -d --build`, polls `http://localhost:8000` until it
  answers, opens the default browser, and prints how to stop the container
  afterward (`docker compose down`).

## A standalone binary (no Python required on the target machine)

### Linux — build it here, right now

Unlike the Windows case below, PyInstaller does not need to cross-compile
for this one — same OS, same architecture. Actually built and run in this
project's own dev environment while writing this:

```
cd launcher
./build_linux_binary.sh
```

Produces `launcher/dist/Delphi`. Move it into the project's root folder
(next to `docker-compose.yml` — `launcher.py` checks for it and fails with a
clear message if it is missing) and run it exactly like `Delphi.sh`. Docker
still needs to be installed on the machine running it; Python does not,
since PyInstaller bundles the interpreter into the binary. Verified in this
environment: the built binary starts, reports "Docker was not found on
PATH" cleanly when Docker is absent (exit code 1, no traceback), and fails
with the same clear "run me from the project root" message when moved
somewhere without `docker-compose.yml` next to it — the one correctness
issue a frozen build introduces (`__file__` resolves inside a temp
extraction dir once frozen, so `REPO_ROOT` is computed from
`sys.executable` instead; see `launcher.py`). *Not* verified: an actual
`docker compose up`, since Docker itself is not installed here — see
`docs/TODO.md`.

### Windows — needs an actual Windows machine

Being honest about a real constraint: PyInstaller does not cross-compile. A
genuine Windows `.exe` has to be *built on Windows* — it cannot be produced
from this project's own Linux development environment (checked: no Windows
toolchain, no Wine either). So the `.exe` itself is not a file that lives in
this repo; `build_windows_exe.bat` is the one-time step that produces it, on
whichever Windows machine you run it from:

```
cd launcher
build_windows_exe.bat
```

This installs PyInstaller and produces `launcher\dist\Delphi.exe`. Move that
file into the project's root folder (next to `docker-compose.yml`) and
double-click it exactly like `Delphi.bat`.

## Stopping Delphi

```
docker compose down
```

from the project root. The container keeps running in the background after
the launcher window closes, by design - closing the launcher is not the same
as stopping Delphi.

## Troubleshooting

- **"Docker was not found on PATH"** - install Docker Desktop
  (<https://www.docker.com/products/docker-desktop/>) and make sure it is
  running before launching.
- **Times out waiting for a response** - run `docker compose logs -f` from
  the project root to see what the container is actually doing; the first
  build can take a few minutes depending on connection speed.
- **AI-phrased answers aren't happening** - add a real `OPENROUTER_API_KEY`
  to `.env` (created automatically on first run from `.env.example`) and
  restart with `docker compose up -d --build`. Delphi runs fully without one
  too - see `docs/decisions.md` ADR-020.

# Delphi - Ashen Era Knowledge Engine, packaged.
#
# One image runs `ui/app.py`, which pulls in all three teams' code
# (extraction/, graph/, shared/) as Python imports - there is no separate
# service per team, so there is no separate image per team either
# (AGENT.md's "one graph, not two" applies the same way here).
#
# The corpus (Ashen_Era_Archive/) is baked into the image via the plain
# COPY below, same as it already lives in this git repo (AGENT.md's
# read-only rule is about the working tree, not about a build-time COPY
# into a separate image layer - nothing here writes back into the source).

FROM python:3.10-slim

WORKDIR /app

# Dependencies first, in their own layer, so an app-code-only change does
# not force a reinstall of every package on the next build.
COPY extraction/requirements.txt extraction/requirements.txt
COPY graph/requirements.txt graph/requirements.txt
COPY ui/requirements.txt ui/requirements.txt
RUN pip install --no-cache-dir \
        -r extraction/requirements.txt \
        -r graph/requirements.txt \
        -r ui/requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1
EXPOSE 8000

# Dependency-free healthcheck (same reasoning as shared/clients/retry.py's
# "no new dependency for one HTTP call") - urllib is stdlib. Streamlit
# serves its own health endpoint at /_stcore/health (verified in this
# environment - see docs/decisions.md ADR-025).
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/_stcore/health', timeout=2)" || exit 1

# Streamlit since 2026-08-31 (ADR-025) - was `python -m ui.app` (Flask).
CMD ["streamlit", "run", "ui/app.py", "--server.port=8000", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]

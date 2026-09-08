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
# "no new dependency for one HTTP call") - urllib is stdlib. ui/server.py
# (stdlib http.server, 2026-09-08 - see comparison dossier "Two Routers,
# One Corpus" ss4) serves the index page at "/" with a plain 200.
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/', timeout=2)" || exit 1

# stdlib http.server since 2026-09-08 - was `streamlit run ui/app.py` (ADR-025).
CMD ["python", "-m", "ui.server", "--host=0.0.0.0", "--port=8000"]

"""Tests for the launcher's pure/file-system logic.

Docker, the network, and the browser are the parts a test cannot honestly
exercise here - this covers what actually can be checked without them:
env-file bootstrapping, the repo-root sanity check, and the health poll's
success/timeout paths with `urlopen` faked.
"""

from __future__ import annotations

import urllib.error

import pytest

import launcher.launcher as launcher


@pytest.fixture()
def project(tmp_path, monkeypatch):
    """A throwaway directory standing in for the real project root."""
    (tmp_path / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    monkeypatch.setattr(launcher, "REPO_ROOT", tmp_path)
    return tmp_path


def test_ensure_env_file_creates_it_from_the_example_when_missing(project):
    (project / ".env.example").write_text("OPENROUTER_API_KEY=\n", encoding="utf-8")

    launcher._ensure_env_file()

    created = project / ".env"
    assert created.is_file()
    assert created.read_text(encoding="utf-8") == "OPENROUTER_API_KEY=\n"


def test_ensure_env_file_never_overwrites_an_existing_env(project):
    (project / ".env.example").write_text("OPENROUTER_API_KEY=\n", encoding="utf-8")
    (project / ".env").write_text("OPENROUTER_API_KEY=a-real-key\n", encoding="utf-8")

    launcher._ensure_env_file()

    assert (project / ".env").read_text(encoding="utf-8") == "OPENROUTER_API_KEY=a-real-key\n"


def test_ensure_env_file_does_nothing_when_neither_file_exists(project):
    launcher._ensure_env_file()
    assert not (project / ".env").exists()


def test_check_repo_root_passes_when_compose_file_present(project):
    launcher._check_repo_root()  # must not raise


def test_check_repo_root_fails_clearly_when_run_from_the_wrong_place(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "REPO_ROOT", tmp_path)  # no docker-compose.yml here
    with pytest.raises(SystemExit) as excinfo:
        launcher._check_repo_root()
    assert excinfo.value.code == 1


def test_wait_until_healthy_returns_true_on_a_200(monkeypatch):
    class _FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(launcher.urllib.request, "urlopen", lambda *a, **k: _FakeResponse())
    assert launcher._wait_until_healthy(timeout_s=5) is True


def test_wait_until_healthy_times_out_when_the_server_never_answers(monkeypatch):
    def _always_refused(*args, **kwargs):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(launcher.urllib.request, "urlopen", _always_refused)
    monkeypatch.setattr(launcher.time, "sleep", lambda _: None)  # do not actually wait
    assert launcher._wait_until_healthy(timeout_s=0.01) is False

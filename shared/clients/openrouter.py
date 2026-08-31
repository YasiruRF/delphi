"""OpenRouter client for the answer-writer's phrasing step.

Per project decision 2026-08-31: final answer phrasing (`graph/src/answer/writer.py`)
runs through OpenRouter, not Gemini - Gemini stays the OCR client
(`shared/clients/gemini.py`) and is untouched by this module. Free-tier
OpenRouter models are rate-limited the same way Gemini's are, so this mirrors
`gemini.py`'s rotation-with-cache design rather than inventing a second one:
several free models tried in order, response cache keyed on the prompt so a
re-run of the same question spends nothing.

Dependency-free by the same rule as `shared/clients/retry.py` - `urllib`
instead of the `requests`/`openai` SDKs, so one HTTP call does not add a new
project dependency.

FREE MODEL LIST, MEASURED NOT GUESSED
--------------------------------------
Fetched live from OpenRouter's own `/api/v1/models` on 2026-08-31, filtered
to ids ending `:free`. OpenRouter's free lineup changes over time - re-check
that endpoint before assuming any of these still exists, the same way
`docs/decisions.md` asks every other claim in this project to be checked
rather than assumed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from shared.clients.retry import DailyQuotaExhausted, RetriesExhausted, with_retry
from shared.settings import get_settings

_LOGGER = logging.getLogger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"

#: Free-tier models in preference order. Each is a separate account/model
#: pairing on OpenRouter's side, so a model that fails does not imply the
#: next one will.
MODEL_ROTATION: tuple[str, ...] = (
    "z-ai/glm-5.2:free",
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
    "minimax/minimax-m3:free",
)

REQUEST_TIMEOUT_S = 60

#: Same reasoning as gemini.py: don't burn five retries on a model when four
#: others with separate quota are waiting; the last one gets the full backoff
#: because then there is nothing else to try.
ATTEMPTS_WHILE_ALTERNATIVES_REMAIN = 2
ATTEMPTS_ON_LAST_MODEL = 5


class AllModelsExhausted(RuntimeError):
    """Raised when every model in the rotation has failed."""


@dataclass
class OpenRouterUsage:
    """Per-model call counts, so quota spend stays visible - same shape as
    `gemini.GeminiUsage` so callers can treat either provider's usage the
    same way."""

    calls: dict[str, int] = field(default_factory=dict)
    exhausted: set[str] = field(default_factory=set)
    cache_hits: int = 0

    def record(self, model: str) -> None:
        self.calls[model] = self.calls.get(model, 0) + 1

    @property
    def total_calls(self) -> int:
        return sum(self.calls.values())

    def summary(self) -> str:
        used = ", ".join(f"{m}={n}" for m, n in self.calls.items()) or "none"
        spent = ", ".join(sorted(self.exhausted)) or "none"
        return f"calls: {used} | cache hits: {self.cache_hits} | exhausted: {spent}"


# -- response cache --------------------------------------------------------
# Separate directory from gemini.py's `.cache/responses/` on purpose: the two
# providers can produce different phrasing for the same prompt text, and a
# shared cache key would let one silently serve the other's answer.


def cache_dir() -> Path:
    return get_settings().cache_dir / "responses_openrouter"


def _cache_key(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:24]


def _cache_path(key: str) -> Path:
    return cache_dir() / key[:2] / f"{key}.json"


def read_cached(prompt: str) -> tuple[str, str] | None:
    path = _cache_path(_cache_key(prompt))
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return record["text"], record["model"]
    except (json.JSONDecodeError, KeyError, OSError):
        return None


def write_cached(prompt: str, text: str, model: str) -> None:
    path = _cache_path(_cache_key(prompt))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {"text": text, "model": model, "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        ),
        encoding="utf-8",
    )


def _call_model(model: str, prompt: str, api_key: str) -> str:
    """One request to OpenRouter's OpenAI-compatible chat endpoint.

    Split out from `OpenRouterPool.generate` so tests can monkeypatch this one
    function and exercise rotation/caching without a network call, the same
    boundary `extraction/src/ocr/ocr.py`'s tests use.
    """
    body = json.dumps(
        {"model": model, "messages": [{"role": "user", "content": prompt}]}
    ).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
        payload = json.loads(response.read().decode("utf-8"))

    # MEASURED, live: OpenRouter can return HTTP 200 with an error body
    # instead of a completion (an invalid/retired model id, in particular) -
    # indexing straight into "choices" then raises a bare KeyError with no
    # indication of what actually went wrong, and that KeyError is not one
    # of the exceptions generate() below (or graph/src/answer/writer.py's
    # fallback) recognises as "try the next model" - it crashed a live
    # request instead of degrading. Raise something informative and
    # retryable-shaped instead.
    if "choices" not in payload:
        raise RuntimeError(f"OpenRouter error for {model}: {payload.get('error', payload)}")

    return (payload["choices"][0]["message"]["content"] or "").strip()


class OpenRouterPool:
    """Calls OpenRouter, rotating to the next free model on failure.

    Same public shape as `gemini.GeminiPool` (`generate(contents) ->
    (text, model)`) so `graph/src/answer/writer.py` can treat either provider
    as an interchangeable phrasing backend.
    """

    def __init__(self, models: tuple[str, ...] = MODEL_ROTATION) -> None:
        settings = get_settings()
        if not settings.openrouter_api_key:
            raise RuntimeError(
                "OPENROUTER_API_KEY is not set. Get a free key at "
                "https://openrouter.ai/keys and add it to .env"
            )
        self._api_key = settings.openrouter_api_key
        self._models = models
        self.usage = OpenRouterUsage()

    @property
    def available(self) -> list[str]:
        return [m for m in self._models if m not in self.usage.exhausted]

    def generate(
        self,
        contents: list[str],
        *,
        description: str = "OpenRouter call",
        use_cache: bool = True,
    ) -> tuple[str, str]:
        """Send a request, trying each available model in turn.

        Returns:
            A (text, model_used) tuple.

        Raises:
            AllModelsExhausted: If every model in the rotation failed.
        """
        prompt = "\n".join(contents)
        if use_cache:
            cached = read_cached(prompt)
            if cached is not None:
                self.usage.cache_hits += 1
                _LOGGER.info(
                    "Cache hit for %s (model %s) - no API call needed", description, cached[1]
                )
                return cached

        last_error: Exception | None = None
        candidates = self.available
        for position, model in enumerate(candidates):
            is_last = position == len(candidates) - 1
            _LOGGER.info("Trying %s on %s...", model, description)

            def call(model: str = model) -> str:
                return _call_model(model, prompt, self._api_key)

            try:
                text = with_retry(
                    call,
                    description=f"{description} [{model}]",
                    attempts=(
                        ATTEMPTS_ON_LAST_MODEL
                        if is_last
                        else ATTEMPTS_WHILE_ALTERNATIVES_REMAIN
                    ),
                )
                self.usage.record(model)
                if use_cache:
                    write_cached(prompt, text, model)
                return text, model
            except RetriesExhausted as error:
                # Transient failure on this model - try the next one.
                last_error = error
                continue
            except DailyQuotaExhausted as error:
                self.usage.exhausted.add(model)
                last_error = error
                continue
            except urllib.error.HTTPError as error:
                if error.code in (401, 402, 403, 404):
                    # Bad key, out of credit, or a retired model - not
                    # transient. Retire it and try the next.
                    self.usage.exhausted.add(model)
                    last_error = error
                    continue
                raise
            except OSError as error:
                # MEASURED, live: a container with no outbound route raises
                # a bare `URLError("Network is unreachable")` here, which
                # `with_retry` does not recognise as retryable (no "429"/
                # "5xx"/"timeout" in the text) and re-raises unchanged - this
                # branch is what stops that from crashing the whole call
                # instead of trying the next model / eventually reporting
                # AllModelsExhausted.
                last_error = error
                continue
            except Exception as error:  # noqa: BLE001 - see module docstring
                # Same reasoning as shared/clients/retry.py's own broad catch:
                # "we would rather over-match than crash a demo". A malformed
                # response from one model (the `_call_model` "choices" check
                # above raises RuntimeError for this) must not take down a
                # live request when four other models in the rotation might
                # still work - try the next one rather than propagate.
                last_error = error
                continue

        raise AllModelsExhausted(
            f"{description}: all {len(self._models)} free OpenRouter models "
            f"failed. {self.usage.summary()}. Last error: {last_error}"
        )

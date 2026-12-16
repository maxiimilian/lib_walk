"""The LLMs behind steps 2, 3, 3b, 3c, 3d, the group names and the app's assistant.

The config names any number of them under `llms`, each with a provider: "local" (any OpenAI-style server, e.g. vLLM
with Qwen from start_vllm_qwen.sh) or "openrouter" (api_key_env names the variable that holds the key), a model, and
whatever of the provider's settings (`llm.providers.<provider>`) differs. Each use picks one by name: llm.steps and
llm.chat ("" is off); the group names use the LLM the app's assistant has chosen. The same scripts thus run on the GPU
workstation, a laptop and a small server. `concurrency` caps the requests in flight. OpenRouter's `reasoning` sets the
reasoning effort of the steps and names ("none"; "default" sends nothing, for models whose reasoning cannot be turned
off), and `routing` adds provider preferences (e.g. quantizations). Reasoning counts against max_tokens, so with
reasoning on every call gets REASONING_HEADROOM more.

Every answer of the steps and names is a pydantic model decoded with a JSON schema (`parse`). vLLM enforces the schema
while decoding. OpenRouter routes only to providers that support structured outputs (`require_parameters`); whether
a provider enforces every keyword (string and list lengths) is up to the provider: text fields of type short(n) are cut
to their length, as vLLM does while decoding. An answer that does not fit the schema (a provider may also break one off
midway and call it complete) is asked for again, ATTEMPTS times in all; after that the paper waits for the next run. The assistant (chat.py) streams with tool calls instead.
"""

import atexit
from dataclasses import dataclass, field
import functools
import threading
import time
from typing import Annotated

from openai import NotFoundError, OpenAI, omit
from pydantic import BaseModel, BeforeValidator, StringConstraints, ValidationError

from .config import SETTINGS, cfg, secret

PROVIDERS = ("local", "openrouter")
# The house style (CLAUDE.md, Conventions), for every prompt whose answer people read. Not in step 2's prompts (they key
# its caches) nor the group names' (its cache would reset).
STYLE = "Style of everything you write: 'and', never '&', and the Oxford comma in lists of three or more (a, b, and c)."
REASONING_HEADROOM = 8192
ATTEMPTS = 3  # requests for one answer, if what comes back does not fit the schema
PROBE_TTL = 30  # seconds an answer to "is the server up?" is kept


def short(n: int):
    """The type of a text field of at most n characters: the limit is in the JSON schema, and a longer answer is cut."""
    return Annotated[str, StringConstraints(max_length=n), BeforeValidator(lambda s: s[:n] if isinstance(s, str) else s)]


@dataclass(frozen=True)
class Backend:
    name: str            # the LLM's name under llms
    provider: str        # "local" or "openrouter"
    base_url: str
    model: str
    key_env: str
    concurrency: int
    reasoning: str = "none"                      # OpenRouter only
    routing: dict = field(default_factory=dict)  # OpenRouter only: provider preferences

    @property
    def label(self) -> str:
        return self.model if self.provider == "local" else f"{self.model} (OpenRouter)"

    def key(self) -> str:
        return secret(self.key_env) if self.key_env else "not-needed"

    def extra_body(self) -> dict:
        """What the provider needs beyond the OpenAI API, for every request."""
        if self.provider == "local":
            # Qwen3 thinks by default; with thinking on, the answer comes back empty.
            return {"chat_template_kwargs": {"enable_thinking": False}}
        # only providers that take every parameter sent (the JSON schema, the tools)
        return {"provider": {**self.routing, "require_parameters": True}}


def names() -> list[str]:
    """The LLMs the config sets up, by name."""
    return list(SETTINGS.get("llms") or {})


def provider_settings(provider: str) -> dict:
    if provider not in PROVIDERS:
        raise SystemExit(f"An LLM's provider is one of {', '.join(PROVIDERS)}, not {provider!r}")
    return dict(((SETTINGS.get("llm") or {}).get("providers") or {}).get(provider) or {})


def backend(name: str) -> Backend:
    entries = SETTINGS.get("llms") or {}
    if name not in entries:
        raise SystemExit(f"No LLM {name!r} under llms in the config (there: {', '.join(entries) or 'none'})")
    entry = entries[name] or {}
    c = {**provider_settings(entry.get("provider", "")), **entry}
    return Backend(name, c["provider"], c.get("base_url", ""), c.get("model", ""), c.get("api_key_env", ""),
                   int(c.get("concurrency", 8)), str(c.get("reasoning", "none")), dict(c.get("routing") or {}))


STEPS = cfg.llm.steps  # the LLM of the pipeline's steps


@functools.cache
def client(name: str = STEPS) -> OpenAI:
    """Checked on first use, so that modules importing a step (the UI server) need no working LLM settings."""
    if not name:
        raise SystemExit("No LLM for this use: set llm.steps or llm.chat in the config to a name under llms")
    b = backend(name)
    if not b.model:
        raise SystemExit(f"Set llms.{name}.model in the config, e.g. an id from "
                         "https://openrouter.ai/models?supported_parameters=structured_outputs")
    if not b.key():
        raise SystemExit(f"Set {b.key_env} in .env to the API key of llms.{name}")
    return OpenAI(base_url=b.base_url, api_key=b.key(), max_retries=5, timeout=cfg.llm.timeout)


_probes: dict[str, tuple[float, bool]] = {}


def available(name: str) -> bool:
    """Whether the LLM is set up and, for a local server, answers now (asked at most every PROBE_TTL seconds)."""
    if name not in names():
        return False
    b = backend(name)
    if b.provider == "openrouter":
        return bool(b.model and b.key_env and secret(b.key_env))
    at, up = _probes.get(name, (0.0, False))
    if time.time() - at > PROBE_TTL:
        try:
            client(name).with_options(timeout=2, max_retries=0).models.list()
            up = True
        except (Exception, SystemExit):  # SystemExit: the settings are incomplete
            up = False
        _probes[name] = (time.time(), up)
    return up


_contexts: dict[str, tuple[float, int | None]] = {}


def context_length(name: str) -> int | None:
    """The local server's context in tokens (vLLM reports max_model_len with its models), asked at most every
    PROBE_TTL seconds; None if it does not say."""
    at, n = _contexts.get(name, (0.0, None))
    if time.time() - at > PROBE_TTL:
        try:
            ms = client(name).with_options(timeout=5, max_retries=0).models.list().data
            m = next((m for m in ms if m.id == backend(name).model), ms[0] if ms else None)
            n = (m.model_extra or {}).get("max_model_len") if m else None
        except (Exception, SystemExit):
            n = None
        _contexts[name] = (time.time(), n)
    return n


def workers(default: int, name: str = STEPS) -> int:
    """Requests in flight: the caller's own default, capped by the LLM's concurrency."""
    return max(1, min(default, backend(name).concurrency))


_no_temperature: set[str] = set()  # OpenRouter models that turned out not to take one (GPT-6, Claude 5.5, ...)
_usage = {"calls": 0, "prompt": 0, "completion": 0, "cost": 0.0}
_lock = threading.Lock()


def parse[T: BaseModel](messages: list[dict], response_format: type[T], max_tokens: int, temperature: float = 0.1,
                        name: str = STEPS, model: str = "") -> T:
    """The answer as a `response_format`, from LLM `name` with `model` (default: the one configured for it; another
    model only for an OpenRouter LLM)."""
    b = backend(name)
    extra = b.extra_body()
    if b.provider == "openrouter":
        if b.reasoning != "default":
            extra["reasoning"] = {"effort": b.reasoning, "exclude": True}
        if b.reasoning != "none":
            max_tokens += REASONING_HEADROOM
    model, attempt = model or b.model, 1
    while True:
        try:
            resp = client(name).chat.completions.parse(
                model=model,
                temperature=omit if model in _no_temperature else temperature,
                max_tokens=max_tokens,
                messages=messages,
                response_format=response_format,
                extra_body=extra,
            )
            break
        except ValidationError:
            if attempt == ATTEMPTS:
                raise
            attempt += 1
        except NotFoundError:  # OpenRouter: no provider takes every parameter sent
            if b.provider != "openrouter" or model in _no_temperature:
                raise
            _no_temperature.add(model)
    record_usage(resp.usage)
    choice = resp.choices[0]
    if choice.message.parsed is None:
        raise ValueError(f"no parsable response (finish: {choice.finish_reason}, refusal: {choice.message.refusal})")
    return choice.message.parsed


def record_usage(usage) -> dict:
    """Adds a response's token counts (and OpenRouter's cost) to the run's total; returns them."""
    if not usage:
        return {}
    out = {"prompt": usage.prompt_tokens, "completion": usage.completion_tokens,
           "cost": (usage.model_extra or {}).get("cost") or 0.0}  # cost: OpenRouter only
    with _lock:
        _usage["calls"] += 1
        for k, v in out.items():
            _usage[k] += v
    return out


@atexit.register
def _report() -> None:
    if _usage["calls"]:
        cost = f", ${_usage['cost']:.2f}" if _usage["cost"] else ""
        print(f"LLM calls: {_usage['calls']}, {_usage['prompt']:,} prompt and {_usage['completion']:,} completion tokens{cost}")

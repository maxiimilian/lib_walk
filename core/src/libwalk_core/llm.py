"""The LLMs behind steps 2, 3, 3b, 3c, 3d, the group names and the app's assistant.

Two, set in [llm.local] and [llm.openrouter] of the config, each optional: a local OpenAI-style server (vLLM with
Qwen, start_vllm_qwen.sh) and OpenRouter (api_key_env names the variable that holds the key). Each use picks one:
llm.steps and llm.chat are "local", "openrouter" or "" (off); the group names use the LLM the app's assistant has chosen. The same scripts thus run on the
GPU workstation and on a small server. `concurrency` caps the requests in flight. OpenRouter's `reasoning` sets the
reasoning effort of the steps and names ("none"; "default" sends nothing, for models whose reasoning cannot be
turned off). Reasoning counts against max_tokens, so with reasoning on every call gets REASONING_HEADROOM more.

Every answer of the steps and names is a pydantic model decoded with a JSON schema (`parse`). vLLM enforces the schema
while decoding. OpenRouter routes only to providers that support structured outputs (`require_parameters`); whether
a provider enforces every keyword (string and list lengths) is up to the provider, so an answer that breaks one fails
validation and that paper is retried on the next run. The assistant (chat.py) streams with tool calls instead.
"""

import atexit
from dataclasses import dataclass
import functools
import threading
import time

from openai import OpenAI
from pydantic import BaseModel

from .config import cfg, secret

BACKENDS = ("local", "openrouter")
REASONING_HEADROOM = 8192
PROBE_TTL = 30  # seconds an answer to "is the server up?" is kept


@dataclass(frozen=True)
class Backend:
    name: str            # "local" or "openrouter"
    base_url: str
    model: str
    key_env: str
    concurrency: int
    reasoning: str       # OpenRouter only

    @property
    def label(self) -> str:
        return self.model if self.name == "local" else f"{self.model} (OpenRouter)"

    def key(self) -> str:
        return secret(self.key_env) if self.key_env else "not-needed"


def backend(name: str) -> Backend:
    if name not in BACKENDS:
        raise SystemExit(f"An LLM in [llm] of the config is one of {', '.join(BACKENDS)}, not {name!r}")
    c = getattr(cfg.llm, name)
    return Backend(name, c.base_url, c.model, c.api_key_env, int(c.concurrency), getattr(c, "reasoning", "none"))


STEPS = cfg.llm.steps  # the LLM of the pipeline's steps


@functools.cache
def client(name: str = STEPS) -> OpenAI:
    """Checked on first use, so that modules importing a step (the UI server) need no working LLM settings."""
    if not name:
        raise SystemExit("No LLM for this use: set it in [llm] of the config")
    b = backend(name)
    if not b.model:
        raise SystemExit(f"Set llm.{name}.model in the config, e.g. an id from "
                         "https://openrouter.ai/models?supported_parameters=structured_outputs")
    if not b.key():
        raise SystemExit(f"Set {b.key_env} to the API key of llm.{name}")
    return OpenAI(base_url=b.base_url, api_key=b.key(), max_retries=5, timeout=cfg.llm.timeout)


_probes: dict[str, tuple[float, bool]] = {}


def available(name: str) -> bool:
    """Whether the LLM is set up and, for a local server, answers now (asked at most every PROBE_TTL seconds)."""
    if name not in BACKENDS:
        return False
    if name == "openrouter":
        b = backend(name)
        return bool(b.key_env and secret(b.key_env))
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


_usage = {"calls": 0, "prompt": 0, "completion": 0, "cost": 0.0}
_lock = threading.Lock()


def parse[T: BaseModel](messages: list[dict], response_format: type[T], max_tokens: int, temperature: float = 0.1,
                        name: str = STEPS, model: str = "") -> T:
    """The answer as a `response_format`, from LLM `name` with `model` (default: the one configured for it)."""
    b = backend(name)
    if b.name == "local":
        # Qwen3 thinks by default; with thinking on, the answer comes back empty.
        extra = {"chat_template_kwargs": {"enable_thinking": False}}
    else:
        extra = {"provider": {"require_parameters": True}}
        if b.reasoning != "default":
            extra["reasoning"] = {"effort": b.reasoning, "exclude": True}
        if b.reasoning != "none":
            max_tokens += REASONING_HEADROOM
    resp = client(name).chat.completions.parse(
        model=model or b.model,
        temperature=temperature,
        max_tokens=max_tokens,
        messages=messages,
        response_format=response_format,
        extra_body=extra,
    )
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

"""The LLM behind steps 2, 3, 3b, 3c, 3d and the cluster names: a vLLM server (default) or OpenRouter.

Chosen in the config ([llm] in config/*.toml), so the same scripts run on the GPU workstation and on a small
server: provider "vllm" (any OpenAI-style server at base_url, e.g. start_vllm_qwen.sh) or "openrouter" with
api_key_env naming the variable that holds the key. `concurrency` caps the requests in flight. `reasoning` sets
OpenRouter's reasoning effort ("none"; "default" sends nothing, for models whose reasoning cannot be turned off).
Reasoning counts against max_tokens, so with reasoning on every call gets REASONING_HEADROOM more.

Every answer is a pydantic model decoded with a JSON schema. vLLM enforces the schema while decoding.
OpenRouter routes only to providers that support structured outputs (`require_parameters`); whether a provider
enforces every keyword (string and list lengths) is up to the provider, so an answer that breaks one fails
validation and that paper is retried on the next run.
"""

import atexit
import functools
import threading

from openai import OpenAI
from pydantic import BaseModel

from config import cfg, secret

PROVIDERS = ("vllm", "openrouter")
REASONING_HEADROOM = 8192

PROVIDER = cfg.llm.provider
MODEL = cfg.llm.model
REASONING = cfg.llm.reasoning


@functools.cache
def client() -> OpenAI:
    """Checked on first use, so that modules importing a step (the UI server) need no working LLM settings."""
    if PROVIDER not in PROVIDERS:
        raise SystemExit(f"llm.provider must be one of {', '.join(PROVIDERS)}, not {PROVIDER!r}")
    if not MODEL:
        raise SystemExit("Set llm.model in the config to a model id with structured outputs, e.g. from "
                         "https://openrouter.ai/models?supported_parameters=structured_outputs")
    key = secret(cfg.llm.api_key_env) if cfg.llm.api_key_env else "not-needed"
    if not key:
        raise SystemExit(f"Set {cfg.llm.api_key_env} to the API key for llm.provider = {PROVIDER!r}")
    return OpenAI(base_url=cfg.llm.base_url, api_key=key, max_retries=5, timeout=cfg.llm.timeout)


def workers(default: int) -> int:
    """Requests in flight: the step's own default, capped by llm.concurrency."""
    return max(1, min(default, int(cfg.llm.concurrency)))


_usage = {"calls": 0, "prompt": 0, "completion": 0, "cost": 0.0}
_lock = threading.Lock()


def parse[T: BaseModel](messages: list[dict], response_format: type[T], max_tokens: int, temperature: float = 0.1) -> T:
    if PROVIDER == "vllm":
        # Qwen3 thinks by default; with thinking on, the answer comes back empty.
        extra = {"chat_template_kwargs": {"enable_thinking": False}}
    else:
        extra = {"provider": {"require_parameters": True}}
        if REASONING != "default":
            extra["reasoning"] = {"effort": REASONING, "exclude": True}
        if REASONING != "none":
            max_tokens += REASONING_HEADROOM
    resp = client().chat.completions.parse(
        model=MODEL,
        temperature=temperature,
        max_tokens=max_tokens,
        messages=messages,
        response_format=response_format,
        extra_body=extra,
    )
    if resp.usage:
        with _lock:
            _usage["calls"] += 1
            _usage["prompt"] += resp.usage.prompt_tokens
            _usage["completion"] += resp.usage.completion_tokens
            _usage["cost"] += (resp.usage.model_extra or {}).get("cost") or 0.0  # OpenRouter only
    choice = resp.choices[0]
    if choice.message.parsed is None:
        raise ValueError(f"no parsable response (finish: {choice.finish_reason}, refusal: {choice.message.refusal})")
    return choice.message.parsed


@atexit.register
def _report() -> None:
    if _usage["calls"]:
        cost = f", ${_usage['cost']:.2f}" if _usage["cost"] else ""
        print(f"LLM {PROVIDER}/{MODEL}: {_usage['calls']} calls, {_usage['prompt']:,} prompt and "
              f"{_usage['completion']:,} completion tokens{cost}")

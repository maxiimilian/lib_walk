"""The LLM behind steps 2, 3, 3b and 3c: the local vLLM server (default) or OpenRouter.

Chosen by environment variables, so the same scripts run on the GPU workstation and on a small server:
    LLM_PROVIDER=openrouter OPENROUTER_API_KEY=... LLM_MODEL=<openrouter model id> uv run python step_3_summarize.py
LLM_MODEL and LLM_BASE_URL override the provider's model and address (e.g. vLLM on another machine);
LLM_CONCURRENCY caps the requests in flight.
LLM_REASONING sets OpenRouter's reasoning effort (default 'none'; 'default' sends nothing, for models whose
reasoning cannot be turned off). Reasoning counts against max_tokens, so with reasoning on every call gets
REASONING_HEADROOM more.

Every answer is a pydantic model decoded with a JSON schema. vLLM enforces the schema while decoding.
OpenRouter routes only to providers that support structured outputs (`require_parameters`); whether a provider
enforces every keyword (string and list lengths) is up to the provider, so an answer that breaks one fails
validation and that paper is retried on the next run.
"""

import atexit
import functools
import os
import threading

from openai import OpenAI
from pydantic import BaseModel

PROVIDERS = {
    "vllm": {"base_url": "http://localhost:8001/v1", "model": "qwen3.8-27b", "key_env": None},  # start_vllm_qwen.sh
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "model": None, "key_env": "OPENROUTER_API_KEY"},
}
REASONING_HEADROOM = 8192
TIMEOUT = 1200  # seconds per request; long papers on a busy server

PROVIDER = os.environ.get("LLM_PROVIDER", "vllm")
MODEL = os.environ.get("LLM_MODEL") or PROVIDERS.get(PROVIDER, {}).get("model")
REASONING = os.environ.get("LLM_REASONING", "none")


@functools.cache
def client() -> OpenAI:
    """Checked on first use, so that modules importing a step (the UI server) need no LLM settings."""
    if PROVIDER not in PROVIDERS:
        raise SystemExit(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}, not {PROVIDER!r}")
    p = PROVIDERS[PROVIDER]
    if not MODEL:
        raise SystemExit(f"Set LLM_MODEL to a model id for LLM_PROVIDER={PROVIDER}, one with structured outputs: "
                         "https://openrouter.ai/models?supported_parameters=structured_outputs")
    key = os.environ.get(p["key_env"], "") if p["key_env"] else "not-needed"
    if not key:
        raise SystemExit(f"Set {p['key_env']} for LLM_PROVIDER={PROVIDER}")
    return OpenAI(base_url=os.environ.get("LLM_BASE_URL") or p["base_url"], api_key=key, max_retries=5, timeout=TIMEOUT)


def workers(default: int) -> int:
    """Requests in flight: the step's own default unless LLM_CONCURRENCY caps it."""
    cap = os.environ.get("LLM_CONCURRENCY")
    return min(default, int(cap)) if cap else default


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

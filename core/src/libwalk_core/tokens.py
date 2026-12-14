"""The LLM's tokenizer (llm.tokenizer), for cutting papers to fit (the pipeline) and counting a conversation's tokens
(the assistant). transformers comes with sentence-transformers, which both the pipeline and the app install."""

import functools
import threading

from .config import cfg

_lock = threading.Lock()


@functools.cache
def _load():
    from transformers import AutoTokenizer  # slow to import; only when something needs counting
    return AutoTokenizer.from_pretrained(cfg.llm.tokenizer)


def tokenizer():
    # transformers' lazy imports are not thread-safe: worker threads must not load it at the same time
    with _lock:
        return _load()

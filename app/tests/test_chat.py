"""The assistant's exchange loop (chat.run) against a fake LLM stream: tool calls, show_papers, the messages it adds."""

import json

from openai.types.chat import ChatCompletionChunk
import pytest

from libwalk_app import chat, mcp_server
from libwalk_core import llm


def chunk(delta: dict, finish: str | None = None, usage: dict | None = None) -> ChatCompletionChunk:
    return ChatCompletionChunk.model_validate({
        "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m", "usage": usage,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    })


class FakeStream(list):
    def close(self):
        pass


class FakeClient:
    """Answers the first call with two tool calls (split over chunks, as servers stream them), the second with text."""

    def __init__(self):
        self.requests = []
        self.chat = self
        self.completions = self

    def with_options(self, **_):
        return self

    def create(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})  # the loop extends its list later
        if len(self.requests) == 1:
            return FakeStream([
                chunk({"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "get_paper", "arguments": '{"paper_'}}]}),
                chunk({"tool_calls": [{"index": 0, "function": {"arguments": 'id": "P1"}'}}]}),
                chunk({"tool_calls": [{"index": 1, "id": "c2", "function": {"name": "show_papers",
                                                                             "arguments": '{"paper_ids": ["P1", "NOPE"], "title": "T"}'}}]}),
                chunk({}, "tool_calls", {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}),
            ])
        return FakeStream([chunk({"content": "It is "}), chunk({"content": "[A](paper:P1)."}, "stop")])


def test_run_with_tools(monkeypatch):
    mcp_server.papers.clear()
    mcp_server.papers["P1"] = {"title": "A", "zotero_key": "Z1", "goal": "Goal text", "authors": ["X"]}
    fake = FakeClient()
    monkeypatch.setattr(llm, "client", lambda name: fake)
    monkeypatch.setattr(chat, "count_tokens", lambda ms: len(json.dumps(ms)) // 4)
    events = list(chat.run([{"role": "user", "content": "earlier"}, {"role": "assistant", "content": "ok"}],
                           "What is it?", "\n\n<view>v</view>",
                           {"manual": {"ids": ["P1", "unknown"]}, "search": {"ids": ["P1"], "label": "words 'a'"},
                            "project": {"ids": ["P1"], "label": "Thesis", "same": True},
                            "bookmark": {"ids": ["P1"], "label": "Read later"}}, "qwen"))
    kinds = [e["type"] for e in events]
    assert kinds == ["tool", "tool_done", "tool", "show_papers", "tool_done", "text", "text", "done"]
    assert events[0]["input"] == {"paper_id": "P1"} and not events[1]["error"] and '"title": "A"' in events[1]["result"]
    assert events[3]["ids"] == ["P1"] and "NOPE" in events[4]["result"]
    done = events[-1]
    assert [m["role"] for m in done["messages"]] == ["user", "assistant", "tool", "tool", "assistant"]
    assert done["messages"][-1]["content"] == "It is [A](paper:P1)."
    assert done["usage"]["prompt"] == 10
    # The user's message carries the view and the selected paper's record; the second call sees the tool results.
    first = fake.requests[0]["messages"]
    assert first[0]["role"] == "system" and first[1]["content"] == "earlier"
    assert "<view>v</view>" in first[-1]["content"] and "<selected_papers count=\"1\">" in first[-1]["content"]
    assert "Goal text" in first[-1]["content"]
    assert '<search_results count="1" label="words \'a\'">' in first[-1]["content"]
    assert '<project_papers count="1" label="Thesis" unchanged="true" />' in first[-1]["content"]
    assert '<bookmarked_papers count="1" label="Read later">' in first[-1]["content"]
    assert [m["role"] for m in fake.requests[1]["messages"][-3:]] == ["assistant", "tool", "tool"]
    assert not any(t["function"]["name"] == "get_embeddings" for t in fake.requests[0]["tools"])


def test_reasoning_details_merge():
    out = []
    chat._merge_details(out, [{"type": "reasoning.text", "text": "a", "index": 0}])
    chat._merge_details(out, [{"type": "reasoning.text", "text": "b", "index": 0, "signature": "s"}])
    assert out == [{"type": "reasoning.text", "text": "ab", "index": 0, "signature": "s"}]


def test_old_tool_results_are_shortened():
    long = {"role": "tool", "tool_call_id": "c", "content": "x" * 5000}
    assert len(chat.shorten(long)["content"]) < 700 and chat.shorten(long)["tool_call_id"] == "c"
    short = {"role": "tool", "tool_call_id": "c", "content": "ok"}
    answer = {"role": "assistant", "content": "y" * 5000}
    assert chat.shorten(short) is short and chat.shorten(answer) is answer


def test_fit_shortens_then_drops_oldest_exchanges(monkeypatch):
    monkeypatch.setattr(chat, "count_tokens", lambda ms: sum(len(m.get("content") or "") for m in ms) // 10)
    sys_, cur = {"role": "system", "content": "s"}, {"role": "user", "content": "now"}
    old = [{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1"},
           {"role": "user", "content": "q2"}, {"role": "assistant", "content": None},
           {"role": "tool", "tool_call_id": "t", "content": "x" * 20000}, {"role": "assistant", "content": "a2"}]
    fits, n, note = chat.fit([sys_, *old, cur], cur, 10_000)  # plenty of room: unchanged
    assert len(fits) == 8 and not note
    fits, n, note = chat.fit([sys_, *old, cur], cur, 1_500)  # this exchange has no tool rounds; the old tool result is
    assert len(fits) == 8 and n < 500 and not note           # shortened (the browser sends them whole)
    big = {"role": "user", "content": "y" * 12000}
    fits, n, note = chat.fit([sys_, *old, big], big, 2_250)  # only without both earlier exchanges
    assert fits == [sys_, big] and "2 oldest" in note and n <= 2_250 - chat.MIN_ANSWER_TOKENS
    with pytest.raises(chat.ContextFull):
        chat.fit([sys_, big], big, 1_000)

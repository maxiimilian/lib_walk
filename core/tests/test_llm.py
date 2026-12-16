from types import SimpleNamespace

from openai import NotFoundError, omit
from pydantic import BaseModel, ValidationError
import pytest

from libwalk_core import llm


@pytest.fixture
def settings(monkeypatch):
    s = {
        "llm": {"providers": {
            "local": {"base_url": "http://localhost:8001/v1", "api_key_env": "", "concurrency": 32},
            "openrouter": {"base_url": "https://openrouter.ai/api/v1", "api_key_env": "ZC_TEST_OR_KEY",
                           "concurrency": 8, "reasoning": "none", "routing": {}},
        }},
        "llms": {
            "qwen": {"provider": "local", "model": "qwen3.8-27b"},
            "remote-qwen": {"provider": "local", "model": "qwen3.8-27b", "base_url": "http://ws:8001/v1"},
            "qwen-or": {"provider": "openrouter", "model": "qwen/qwen3.8-27b", "routing": {"quantizations": ["fp8"]}},
            "deepseek": {"provider": "openrouter", "model": "deepseek/x", "concurrency": 2},
        },
    }
    monkeypatch.setattr(llm, "SETTINGS", s)
    return s


def test_entries_take_their_providers_settings(settings):
    assert llm.names() == ["qwen", "remote-qwen", "qwen-or", "deepseek"]
    q = llm.backend("qwen")
    assert (q.provider, q.base_url, q.concurrency, q.key()) == ("local", "http://localhost:8001/v1", 32, "not-needed")
    assert llm.backend("remote-qwen").base_url == "http://ws:8001/v1"  # the entry wins
    d = llm.backend("deepseek")
    assert (d.base_url, d.concurrency, d.key_env, d.label) == (
        "https://openrouter.ai/api/v1", 2, "ZC_TEST_OR_KEY", "deepseek/x (OpenRouter)")


def test_extra_body(settings):
    assert llm.backend("qwen").extra_body() == {"chat_template_kwargs": {"enable_thinking": False}}
    assert llm.backend("qwen-or").extra_body() == {"provider": {"quantizations": ["fp8"], "require_parameters": True}}
    assert llm.backend("deepseek").extra_body() == {"provider": {"require_parameters": True}}


def test_unknown_names(settings, monkeypatch):
    with pytest.raises(SystemExit, match="no-such"):
        llm.backend("no-such")
    settings["llms"]["odd"] = {"provider": "anthropic", "model": "x"}
    with pytest.raises(SystemExit, match="provider"):
        llm.backend("odd")
    assert not llm.available("no-such")


def test_openrouter_is_available_with_its_key(settings, monkeypatch):
    monkeypatch.delenv("ZC_TEST_OR_KEY", raising=False)
    assert not llm.available("deepseek")
    monkeypatch.setenv("ZC_TEST_OR_KEY", "k")
    assert llm.available("deepseek")


def test_short_text_is_cut_and_keeps_its_limit_in_the_schema():
    class M(BaseModel):
        a: llm.short(5)
        b: list[llm.short(3)]

    m = M.model_validate_json('{"a": "1234567", "b": ["abcd", "x"]}')
    assert m.a == "12345" and m.b == ["abc", "x"]
    assert M.model_json_schema()["properties"]["a"]["maxLength"] == 5


class Answer(BaseModel):
    text: str


def fake_client(monkeypatch, *answers: str) -> list:
    """An LLM that gives these answers in turn; returns the list its requests are added to."""
    requests, left = [], list(answers)

    def parse(**kw):
        requests.append(kw)
        parsed = Answer.model_validate_json(left.pop(0))  # raises as the SDK does
        message = SimpleNamespace(parsed=parsed, refusal=None)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    api = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    monkeypatch.setattr(llm, "client", lambda name: api)
    monkeypatch.setattr(llm, "backend", lambda name: llm.Backend("x", "local", "", "m", "", 1))
    return requests


def test_a_broken_off_answer_is_asked_for_again(monkeypatch):
    requests = fake_client(monkeypatch, '{"text": "brok', '{"text": "whole"}')
    assert llm.parse([], Answer, 10, name="x").text == "whole"
    assert len(requests) == 2


def test_it_gives_up_after_a_few_attempts(monkeypatch):
    requests = fake_client(monkeypatch, *['{"text": "brok'] * 9)
    with pytest.raises(ValidationError):
        llm.parse([], Answer, 10, name="x")
    assert len(requests) == llm.ATTEMPTS


def test_a_model_that_takes_no_temperature(monkeypatch):
    requests = []

    def parse(**kw):
        requests.append(kw["temperature"])
        if kw["model"] == "gone" or kw["temperature"] is not omit:
            raise NotFoundError.__new__(NotFoundError)  # its constructor wants a whole HTTP response
        message = SimpleNamespace(parsed=Answer(text="a"), refusal=None)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=message, finish_reason="stop")])
    api = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    monkeypatch.setattr(llm, "client", lambda name: api)
    monkeypatch.setattr(llm, "backend", lambda name: llm.Backend("x", "openrouter", "", "gpt", "", 1))
    monkeypatch.setattr(llm, "_no_temperature", set())
    assert llm.parse([], Answer, 10, name="x").text == "a"
    assert llm.parse([], Answer, 10, name="x").text == "a"
    assert requests == [0.1, omit, omit]  # asked once with it, then remembered
    with pytest.raises(NotFoundError):    # an unknown model is still an error
        llm.parse([], Answer, 10, name="x", model="gone")

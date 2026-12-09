"""The app's assistant: a chat with an LLM that answers with the MCP server's tools, run in the UI server.

The browser sends the conversation so far, the new message, a note of what its map shows and the papers the user
selected; this module calls the LLM llm.chat names (or the one the app picked: the local server or an OpenRouter
model), runs its tool calls in this process (mcp_server's functions, plus show_papers, which the app carries out) and
streams events back. The server keeps no conversation: the browser stores the messages each exchange adds (in the
OpenAI chat format both LLMs speak) and sends them again with the next message, and an exchange that breaks off
adds nothing. API keys stay on the server.
"""

import asyncio
from collections.abc import Iterator
import functools
import json
import time

import httpx

from config import cfg
from library import facet_text
import llm
import mcp_server

MAX_ROUNDS = 16            # model calls per message; each tool round is one
MAX_TOKENS = 8192          # per model call
SELECTION_FULL = 12        # selected papers that go with their full records (Qwen has 32k tokens of context)
SELECTION_BRIEF = 100      # and up to this many by title, year and goal; more by id
NO_TOOLS = {"get_embeddings"}  # raw vectors are of no use in a chat
MODEL_LIST_TTL = 3600

SHOW_PAPERS = {
    "name": "show_papers",
    "description": "Show papers in the app the user is looking at: lists them in the results panel and circles them on "
                   "the map, zoomed to fit. Use it when the user wants to see or explore a set of papers you found, not "
                   "for every search.",
    "parameters": {
        "type": "object",
        "properties": {
            "paper_ids": {"type": "array", "items": {"type": "string"}, "description": "Paper ids (attachment keys)"},
            "title": {"type": "string", "description": "A heading for the list, e.g. 'Large-eddy simulations of stable "
                                                       "boundary layers'"},
        },
        "required": ["paper_ids", "title"],
    },
}

SYSTEM = f"""You are the research assistant in "Library map", a web app for exploring the user's research library.

{mcp_server.INSTRUCTIONS}

In the app, the user explores the library on a map, one facet at a time: papers with similar summaries of that facet \
lie close together and are grouped into clusters, which open level by level (by default topic, then subtopic, then \
intent). Each user message ends with a <view> note saying what the app shows; use it when the user says "this group" \
or "this paper". The user can select papers (Cmd or Ctrl+click on the map or in a list); a message then carries their \
records in <selected_papers>, and "these papers" or "the selection" means them. Answer questions about them from \
those records first; search the library only for what they do not say.

When you name a paper, link it as [its title](paper:ID) with its id (the attachment key); the user can click it to \
open its details. Use show_papers to put the papers of an answer on the map when the user would want to look at them. \
Be concise and say when an answer rests on the LLM-written summaries rather than on the papers. Answer in the user's \
language."""


def _simplify(schema):
    """JSON schemas as pydantic writes them, reduced to what every provider accepts (no titles, no null unions)."""
    if isinstance(schema, list):
        return [_simplify(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for k, v in schema.items():
        if k == "title" or (k == "default" and v is None):
            continue
        if k == "anyOf" and isinstance(v, list):
            rest = [x for x in v if x.get("type") != "null"]
            if len(rest) == 1:
                out.update(_simplify(rest[0]))
                continue
        out[k] = {p: _simplify(s) for p, s in v.items()} if k == "properties" else _simplify(v)
    return out


@functools.cache
def tools() -> list[dict]:
    defs = [{"name": t.name, "description": t.description, "parameters": _simplify(t.input_schema)}
            for t in asyncio.run(mcp_server.mcp.list_tools()) if t.name not in NO_TOOLS]
    return [{"type": "function", "function": d} for d in [*defs, SHOW_PAPERS]]


def run_tool(name: str, args: dict) -> tuple[str, bool]:
    """A tool's result as text, and whether it failed; errors go back to the model, so it can correct its call."""
    if name in NO_TOOLS:
        return f"No tool {name}", True
    try:
        r = asyncio.run(mcp_server.mcp.call_tool(name, args))
    except Exception as e:
        return str(e), True
    return "\n".join(c.text for c in r.content if c.type == "text"), bool(r.is_error)


def show_papers(args: dict) -> tuple[str, bool, list[str]]:
    """show_papers: the papers it names that exist (attachment keys), for the app to show."""
    raw = args.get("paper_ids")
    if not isinstance(raw, list):
        return "paper_ids must be a list of paper ids.", True, []
    found, missing = [], []
    for i in map(str, raw):
        try:
            found.append(mcp_server.resolve(i))
        except Exception:
            missing.append(i)
    found = list(dict.fromkeys(found))
    text = f"Listed {len(found)} papers in the app and circled them on the map."
    if missing:
        text += f" No such papers: {', '.join(missing)}"
    return text, False, found


def selection_note(ids: list[str]) -> str:
    """The selected papers for the user's message: the first SELECTION_FULL with their full records (~700 tokens each),
    the next ones by title, year and goal, any further ones by id."""
    ids = [i for i in dict.fromkeys(ids) if i in mcp_server.papers]
    if not ids:
        return ""
    full = [mcp_server.get_paper(i) for i in ids[:SELECTION_FULL]]
    for r in full:
        r.pop("terms", None)  # vocabulary terms repeat the summaries
    brief = [{"id": i, "title": mcp_server.papers[i]["title"], "year": mcp_server.papers[i].get("year"),
              "goal": facet_text(mcp_server.papers[i], "goal")} for i in ids[SELECTION_FULL:SELECTION_BRIEF]]
    out = f"\n\n<selected_papers count=\"{len(ids)}\">\n{json.dumps(full, ensure_ascii=False)}"
    if brief:
        out += f"\nAnd {len(brief)} more by title and goal (get_paper reads one): {json.dumps(brief, ensure_ascii=False)}"
    if rest := ids[SELECTION_BRIEF:]:
        out += f"\nAnd {len(rest)} more by id: {', '.join(rest)}"
    return out + "\n</selected_papers>"


def _merge_details(into: list[dict], pieces: list[dict]) -> None:
    """OpenRouter streams reasoning details in pieces per index; concatenates their texts."""
    for d in pieces:
        i = d.get("index", len(into))
        while len(into) <= i:
            into.append({})
        cur = into[i]
        for k, v in d.items():
            if k in ("text", "summary", "data") and isinstance(v, str) and isinstance(cur.get(k), str):
                cur[k] += v
            elif v is not None:
                cur[k] = v


def default_model(name: str) -> str:
    b = llm.backend(name)
    return (getattr(cfg.llm.openrouter, "chat_model", "") or b.model) if name == "openrouter" else b.model


def options() -> dict:
    """The LLMs the app may chat with: each one that is set up, with its model and whether it answers now."""
    out = []
    for name in llm.BACKENDS:
        b, model = llm.backend(name), default_model(name)
        # OpenRouter once its key is set: the app then offers its models, also when the config names none
        if b.base_url and (model if name == "local" else llm.available(name)):
            out.append({"id": name, "name": "Local LLM" if name == "local" else "OpenRouter", "model": model,
                        "available": llm.available(name)})
    return {"backends": out, "default": cfg.llm.chat}


_models: dict = {"at": 0.0, "list": []}


def openrouter_models() -> list[dict]:
    """OpenRouter's models with tool calling, cheapest first within a provider; cached for an hour."""
    if time.time() - _models["at"] > MODEL_LIST_TTL or not _models["list"]:
        r = httpx.get(llm.backend("openrouter").base_url.rstrip("/") + "/models",
                      params={"supported_parameters": "tools"}, timeout=20)
        r.raise_for_status()
        _models["list"] = sorted(({"id": m["id"], "name": m.get("name", m["id"]),
                                   "prompt": float(m.get("pricing", {}).get("prompt") or 0) * 1e6,
                                   "completion": float(m.get("pricing", {}).get("completion") or 0) * 1e6,
                                   "context": m.get("context_length")} for m in r.json().get("data", [])),
                                 key=lambda m: m["id"])
        _models["at"] = time.time()
    return _models["list"]


def run(history: list[dict], text: str, view: str, selection: list[str], name: str, model: str = "",
        effort: str = "") -> Iterator[dict]:
    """One exchange: events for the app as they happen. The last, {"type": "done"}, carries the messages it added to
    the conversation; without it (an error, or the browser went away) the exchange adds nothing."""
    b = llm.backend(name)
    if name != "openrouter" or not model:
        model = default_model(name)
    client = llm.client(name).with_options(max_retries=2)
    added = [{"role": "user", "content": text + view + selection_note(selection)}]
    convo = [{"role": "system", "content": SYSTEM}, *history, *added]
    extra = {}
    if b.name == "local":
        extra["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        extra["provider"] = {"require_parameters": True}  # only providers that take tools
        if effort:
            extra["reasoning"] = {"effort": effort}
    usage = {"prompt": 0, "completion": 0, "cost": 0.0}
    for _ in range(MAX_ROUNDS):
        stream = client.chat.completions.create(model=model, messages=convo, tools=tools(), stream=True,
                                                max_tokens=MAX_TOKENS, stream_options={"include_usage": True},
                                                extra_body=extra)
        content, calls, details, finish = "", {}, [], ""
        try:
            for chunk in stream:
                if chunk.usage:
                    for k, v in llm.record_usage(chunk.usage).items():
                        usage[k] += v
                if not chunk.choices:
                    continue
                ch = chunk.choices[0]
                d = ch.delta
                if d.content:
                    content += d.content
                    yield {"type": "text", "text": d.content}
                for tc in d.tool_calls or []:
                    c = calls.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                    if tc.id:
                        c["id"] = tc.id
                    if tc.function and tc.function.name:
                        c["name"] += tc.function.name
                    if tc.function and tc.function.arguments:
                        c["args"] += tc.function.arguments
                if pieces := (d.model_extra or {}).get("reasoning_details"):
                    _merge_details(details, pieces)
                if ch.finish_reason:
                    finish = ch.finish_reason
        finally:
            stream.close()
        calls = [{**c, "id": c["id"] or f"call_{time.time_ns()}_{i}"} for i, c in sorted(calls.items())]
        msg = {"role": "assistant", "content": content or None}
        if calls:
            msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                  "function": {"name": c["name"], "arguments": c["args"] or "{}"}} for c in calls]
        if details:
            msg["reasoning_details"] = details  # some models (e.g. Claude) need their reasoning back with tool results
        convo.append(msg)
        added.append(msg)
        if finish == "length":
            yield {"type": "note", "text": "The answer hit the length limit."}
        if not calls:
            break
        for c in calls:
            try:
                args = json.loads(c["args"] or "{}")
            except json.JSONDecodeError:
                args = None
            yield {"type": "tool", "id": c["id"], "name": c["name"], "input": args}
            if not isinstance(args, dict):
                out, error = "The tool input was not valid JSON.", True
            elif c["name"] == SHOW_PAPERS["name"]:
                out, error, ids = show_papers(args)
                if ids:
                    yield {"type": "show_papers", "ids": ids, "title": str(args.get("title") or "")}
            else:
                out, error = run_tool(c["name"], args)
            yield {"type": "tool_done", "id": c["id"], "result": out, "error": error}
            msg = {"role": "tool", "tool_call_id": c["id"], "content": out}
            convo.append(msg)
            added.append(msg)
    else:
        yield {"type": "note", "text": f"Stopped after {MAX_ROUNDS} rounds of tool calls."}
    yield {"type": "done", "messages": added, "model": model, "usage": usage}


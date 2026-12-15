// The assistant's settings: which of the server's LLMs to chat with (by their names under llms in the server's config,
// which holds the API keys), for an OpenRouter one another model and the reasoning effort. Remembered in this browser.
import { T, fmt } from "../text";


export type BackendId = string;
export type Provider = "local" | "openrouter";
export type Effort = "" | "none" | "low" | "medium" | "high";
export type Backend = { id: BackendId; name: string; provider: Provider; model: string; available: boolean };
export type Options = { backends: Backend[]; default: string };
export type ModelInfo = { id: string; name: string; prompt: number; completion: number; context: number | null };  // $ per million tokens
// model: another OpenRouter model than the LLM's own, for `backend` only
export type Settings = { backend: BackendId; model: string; effort: Effort };

const KEY = "assistant-settings";

export function loadSettings(): Settings {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    // Settings of the old assistant, which called the providers from the browser, held API keys: drop them.
    if (v?.providers) localStorage.removeItem(KEY);
    else if (v) return { backend: v.backend ?? "", model: v.model ?? "", effort: v.effort ?? "" };
  } catch { /* no storage */ }
  return { backend: "", model: "", effort: "" };
}

export function storeSettings(s: Settings) {
  try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* no storage: kept until the page reloads */ }
}

/** The LLM and model the next message (and the group names) go to: the one picked in the settings if the server
 * offers it, else the server's default if it answers, else the first that answers. A choice the server no longer
 * offers (e.g. "local" or "openrouter" from before the config named its LLMs) falls back the same way. */
export function choice(o: Options | null, s: Settings): { backend: Backend; model: string } | null {
  if (!o?.backends.length) return null;
  const answering = (x: Backend | undefined) => x?.available ? x : undefined;
  const b = o.backends.find(x => x.id === s.backend) ?? answering(o.backends.find(x => x.id === o.default))
    ?? o.backends.find(x => x.available) ?? o.backends[0];
  return { backend: b, model: b.provider === "openrouter" && s.backend === b.id ? s.model || b.model : b.model };
}

export async function fetchOptions(): Promise<Options> {
  const r = await fetch("/api/chat");
  if (!r.ok) throw new Error(fmt(T.notes.server_status, { status: r.status }));
  return r.json();
}

export async function fetchModels(): Promise<ModelInfo[]> {
  const r = await fetch("/api/chat/models");
  if (!r.ok) throw new Error(fmt(T.notes.server_status, { status: r.status }));
  const body: { models: ModelInfo[]; error?: string } = await r.json();
  if (body.error) throw new Error(body.error);
  return body.models;
}

// The assistant's settings: which of the server's LLMs to chat with (by their names under llms in the server's config,
// which holds the API keys), for an OpenRouter one another model and the reasoning effort. Remembered in this browser.
import { getJson } from "../api";
import { loadJson, saveJson, saveText } from "../lib/storage";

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
  const none: Settings = { backend: "", model: "", effort: "" }, v = loadJson<Partial<Settings> & { providers?: unknown }>(KEY, none);
  // Settings of the old assistant, which called the providers from the browser, held API keys: drop them.
  if (v.providers) { saveText(KEY, null); return none; }
  return { ...none, ...v };
}

export const storeSettings = (s: Settings) => saveJson(KEY, s);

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

export const fetchOptions = () => getJson<Options>("/api/chat");

export async function fetchModels(): Promise<ModelInfo[]> {
  const body = await getJson<{ models: ModelInfo[]; error?: string }>("/api/chat/models");
  if (body.error) throw new Error(body.error);
  return body.models;
}

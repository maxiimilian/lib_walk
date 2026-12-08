// LLM providers for the assistant and their settings. API keys stay in this browser (localStorage) and go
// only to the provider's API, which the browser calls directly; the library server never sees them.

export type ProviderId = "anthropic" | "openai" | "gemini" | "openrouter" | "custom";
export type Effort = "" | "low" | "medium" | "high" | "xhigh";
export type Provider = {
  id: ProviderId; name: string;
  kind: "anthropic" | "openai";  // the Anthropic Messages API, or OpenAI-style chat completions
  baseURL?: string;              // fixed for the known OpenAI-style providers
  defaultModel?: string;
  keyHint: string;
};
export type ProviderSettings = { key: string; model: string; baseURL?: string; effort?: Effort };
export type Settings = { provider: ProviderId; providers: Record<ProviderId, ProviderSettings> };

export const PROVIDERS: Provider[] = [
  { id: "anthropic", name: "Anthropic (Claude)", kind: "anthropic", defaultModel: "claude-opus-5-5", keyHint: "sk-ant-…" },
  { id: "openai", name: "OpenAI", kind: "openai", baseURL: "https://api.openai.com/v1", keyHint: "sk-…" },
  { id: "gemini", name: "Google Gemini", kind: "openai", baseURL: "https://generativelanguage.googleapis.com/v1beta/openai", keyHint: "AIza…" },
  { id: "openrouter", name: "OpenRouter", kind: "openai", baseURL: "https://openrouter.ai/api/v1", keyHint: "sk-or-…" },
  { id: "custom", name: "OpenAI-compatible server", kind: "openai", keyHint: "optional" },
];
export const providerOf = (id: ProviderId) => PROVIDERS.find(p => p.id === id)!;

const KEY = "assistant-settings";

export function loadSettings(): Settings {
  const fresh: Settings = {
    provider: "anthropic",
    providers: Object.fromEntries(PROVIDERS.map(p => [p.id, { key: "", model: p.defaultModel ?? "", effort: "" }])) as Settings["providers"],
  };
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (v?.providers) return { provider: v.provider in fresh.providers ? v.provider : "anthropic",
      providers: Object.fromEntries(PROVIDERS.map(p => [p.id, { ...fresh.providers[p.id], ...v.providers[p.id] }])) as Settings["providers"] };
  } catch { /* no storage */ }
  return fresh;
}

export function storeSettings(s: Settings) {
  try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* no storage: the keys last until the page reloads */ }
}

export function forgetSettings() {
  try { localStorage.removeItem(KEY); } catch { /* no storage */ }
}

export function baseURLOf(p: Provider, s: ProviderSettings) {
  return (p.baseURL ?? s.baseURL ?? "").replace(/\/+$/, "");
}

/** Whether the provider is set up well enough to send a message. */
export function ready(p: Provider, s: ProviderSettings) {
  return !!s.model && (p.id === "custom" ? !!s.baseURL : !!s.key);
}

/** The models the key can use, from the provider's model list. */
export async function listModels(p: Provider, s: ProviderSettings): Promise<string[]> {
  if (p.kind === "anthropic") {
    const { default: Anthropic } = await import("@anthropic-ai/sdk");
    const client = new Anthropic({ apiKey: s.key, baseURL: s.baseURL || undefined, dangerouslyAllowBrowser: true });
    const ids: string[] = [];
    for await (const m of client.models.list({ limit: 100 })) ids.push(m.id);
    return ids;
  }
  const r = await fetch(baseURLOf(p, s) + "/models", { headers: s.key ? { Authorization: `Bearer ${s.key}` } : {} });
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  const body = await r.json();
  return (body.data ?? body.models ?? []).map((m: { id?: string; name?: string }) => (m.id ?? m.name ?? "").replace(/^models\//, "")).filter(Boolean).sort();
}

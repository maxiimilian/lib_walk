// Labels of each paper, used as drill-down levels and to color the points: the topic tree (step 3c)
// and what a paper contributes (step 3b).
import type { Data, Paper } from "../api";

export const PALETTE = [
  "#4e79a7", "#f28e2b", "#e15759", "#59a14f", "#b07aa1", "#edc948", "#76b7b2", "#ff9da7", "#9c755f", "#499894",
  "#d37295", "#86bcb6", "#b6992d", "#a0cbe8", "#8cd17d", "#f1ce63", "#d4a6c8", "#79706e", "#fabfd2", "#ffbe7d",
];
export const NOISE = "#b4b2ad";
export const color = (k: number) => (k < 0 ? NOISE : PALETTE[k % PALETTE.length]);

export type Category = { name: string; short: string; color: string; definition?: string };
export type Label = {
  name: string;
  help: string;
  cats: Category[];
  of: (p: Paper) => number;  // the paper's category, -1 if it has none
};
export type Labels = Record<string, Label>;

const cat = (name: string, c: string, definition?: string, short = name): Category => ({ name, short, color: c, definition });

// One verb per paper: what it mainly does. 'develops' when a new method is its main contribution,
// otherwise the kind of knowledge it adds.
const INTENT: Category[] = [
  cat("develops", "#d9480f", "Its main contribution is a new or substantially modified method: a parameterization, scheme, formula, model, code, algorithm or instrument."),
  cat("evaluates", "#4e79a7", "Assesses how well existing methods, models, parameterizations or instruments work."),
  cat("applies", "#59a14f", "Uses methods to understand processes, a site or an event."),
  cat("provides data", "#b6992d", "Its main result is a dataset or measurement campaign."),
  cat("reviews", "#b07aa1", "Reviews or summarizes a field."),
  cat("documents", "#79706e", "A manual, user guide or software documentation."),
  cat("other", "#b4b2ad", "None of these."),
];
const INTENT_OF: Record<string, number> = { methods: 1, understanding: 2, data: 3, review: 4, documentation: 5, other: 6 };
const KNOWLEDGE = ["methods", "understanding", "data", "review", "documentation", "other"];

export function buildLabels(D: Pick<Data, "topic_tree" | "components">): Labels {
  const L: Labels = {}, tree = D.topic_tree;
  if (tree) {
    const topics = tree.flatMap(d => d.topics.map(t => ({ d, t })));
    const subs = topics.flatMap(({ d, t }) => t.subtopics.map(s => ({ d, t, s })));
    const topicPaths = topics.map(({ d, t }) => `${d.name} › ${t.name}`);
    const subPaths = subs.map(({ d, t, s }) => `${d.name} › ${t.name} › ${s.name}`);
    L["@domain"] = {
      name: "Domain",
      help: "The top level of your topic tree (Atmosphere, Optics, Space, Methods, ...), from each paper's primary subtopic. Assigned by step 3c.",
      cats: tree.map((d, j) => cat(d.name, color(j), d.definition, d.short || d.name)),
      of: p => (p.topic ? tree.findIndex(d => d.name === p.topic!.domain) : -1),
    };
    L["@topic"] = {
      name: "Topic",
      help: "The second level of your topic tree, from each paper's primary subtopic: what a paper studies. Assigned by step 3c.",
      cats: topics.map(({ t }, j) => cat(t.name, color(j), t.definition, t.short || t.name)),
      of: p => (p.topic ? topicPaths.indexOf(p.topic.topic) : -1),
    };
    L["@subtopic"] = {
      name: "Subtopic",
      help: "The third level of your topic tree. Each paper has one primary subtopic, what it advances; its tags are not used here.",
      cats: subs.map(({ t, s }, j) => cat(`${t.name} › ${s.name}`, color(j), s.definition, s.short || s.name)),
      of: p => (p.topic ? subPaths.indexOf(p.topic.subtopic) : -1),
    };
  }
  if (D.components) {
    const names = D.components.map(c => c.name);
    L["@component"] = {
      name: "Model component",
      help: "The part of a model a paper works on, if any: a turbulence scheme, cloud microphysics, radiation, the dynamical core, ... From step 3d and your list in components.yaml; colors and splits use the main one.",
      cats: D.components.map((c, j) => cat(c.name, color(j), c.definition)),
      of: p => (p.component?.main ? names.indexOf(p.component.main) : -1),
    };
  }
  L["@intent"] = {
    name: "Intent",
    help: "What a paper mainly does: develops a new method, evaluates existing ones, applies them to understand the atmosphere, provides data, reviews or documents. From step 3b.",
    cats: INTENT,
    of: p => {
      const c = p.contribution;
      if (!c) return -1;
      return c.new_method && c.method_is_main ? 0 : INTENT_OF[c.knowledge] ?? 6;
    },
  };
  L["@method"] = {
    name: "New method",
    help: "Whether a paper contributes a new method, and whether that is its main contribution. From step 3b.",
    cats: [
      cat("New method, main contribution", "#d9480f", undefined, "main"),
      cat("New method besides other results", "#f2a541", undefined, "besides"),
      cat("No new method", "#4e79a7", undefined, "none"),
    ],
    of: p => { const c = p.contribution; return !c ? -1 : !c.new_method ? 2 : c.method_is_main ? 0 : 1; },
  };
  L["@knowledge"] = {
    name: "Kind of knowledge",
    help: "The main kind of knowledge a paper adds, besides any new method. From step 3b.",
    cats: KNOWLEDGE.map((k, j) => cat(k, INTENT[j + 1].color)),
    of: p => (p.contribution ? KNOWLEDGE.indexOf(p.contribution.knowledge) : -1),
  };
  return L;
}

export const intentOf = (L: Labels, p: Paper): Category | null => {
  const j = L["@intent"].of(p);
  return j < 0 ? null : L["@intent"].cats[j];
};

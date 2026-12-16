// Labels of each paper, used as drill-down levels and to color the points: the topic tree (step 3c)
// and what a paper contributes (step 3b).
import type { Data, Paper } from "../api";
import { T } from "../text";

/** Between the parts of a topic tree path, e.g. 'Optics › Imaging'. */
export const SEP = " › ";

const PALETTE = [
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
  cat("develops", "#d9480f", T.labels.intents.develops),
  cat("evaluates", "#4e79a7", T.labels.intents.evaluates),
  cat("applies", "#59a14f", T.labels.intents.applies),
  cat("provides data", "#b6992d", T.labels.intents["provides data"]),
  cat("reviews", "#b07aa1", T.labels.intents.reviews),
  cat("documents", "#79706e", T.labels.intents.documents),
  cat("other", "#b4b2ad", T.labels.intents.other),
];
const INTENT_OF: Record<string, number> = { methods: 1, understanding: 2, data: 3, review: 4, documentation: 5, other: 6 };
const KNOWLEDGE = ["methods", "understanding", "data", "review", "documentation", "other"];

export function buildLabels(D: Pick<Data, "topic_tree" | "components">): Labels {
  const L: Labels = {}, tree = D.topic_tree;
  if (tree) {
    const topics = tree.flatMap(d => d.topics.map(t => ({ d, t })));
    const subs = topics.flatMap(({ d, t }) => t.subtopics.map(s => ({ d, t, s })));
    const topicPaths = topics.map(({ d, t }) => d.name + SEP + t.name);
    const subPaths = subs.map(({ d, t, s }) => [d.name, t.name, s.name].join(SEP));
    L["@domain"] = {
      name: T.labels.domain,
      help: T.labels.domain_help,
      cats: tree.map((d, j) => cat(d.name, color(j), d.definition, d.short || d.name)),
      of: p => (p.topic ? tree.findIndex(d => d.name === p.topic!.domain) : -1),
    };
    L["@topic"] = {
      name: T.labels.topic,
      help: T.labels.topic_help,
      cats: topics.map(({ t }, j) => cat(t.name, color(j), t.definition, t.short || t.name)),
      of: p => (p.topic ? topicPaths.indexOf(p.topic.topic) : -1),
    };
    L["@subtopic"] = {
      name: T.labels.subtopic,
      help: T.labels.subtopic_help,
      cats: subs.map(({ t, s }, j) => cat(t.name + SEP + s.name, color(j), s.definition, s.short || s.name)),
      of: p => (p.topic ? subPaths.indexOf(p.topic.subtopic) : -1),
    };
  }
  if (D.components) {
    const names = D.components.map(c => c.name);
    L["@component"] = {
      name: T.labels.component,
      help: T.labels.component_help,
      cats: D.components.map((c, j) => cat(c.name, color(j), c.definition)),
      of: p => (p.component?.main ? names.indexOf(p.component.main) : -1),
    };
  }
  L["@intent"] = {
    name: T.labels.intent,
    help: T.labels.intent_help,
    cats: INTENT,
    of: p => {
      const c = p.contribution;
      if (!c) return -1;
      return c.new_method && c.method_is_main ? 0 : INTENT_OF[c.knowledge] ?? 6;
    },
  };
  L["@method"] = {
    name: T.labels.method,
    help: T.labels.method_help,
    cats: [
      cat(T.labels.methods.main, "#d9480f", undefined, "main"),
      cat(T.labels.methods.besides, "#f2a541", undefined, "besides"),
      cat(T.labels.methods.none, "#4e79a7", undefined, "none"),
    ],
    of: p => { const c = p.contribution; return !c ? -1 : !c.new_method ? 2 : c.method_is_main ? 0 : 1; },
  };
  L["@knowledge"] = {
    name: T.labels.knowledge,
    help: T.labels.knowledge_help,
    cats: KNOWLEDGE.map((k, j) => cat(k, INTENT[j + 1].color)),
    of: p => (p.contribution ? KNOWLEDGE.indexOf(p.contribution.knowledge) : -1),
  };
  return L;
}

/** The intent with the method it develops, if that is the paper's main contribution: 'develops: ANN-MOST'. */
export const intentText = (intent: Category, p: Paper) =>
  intent.name + (p.contribution?.new_method && p.contribution.method_is_main ? `: ${p.contribution.new_method}` : "");

export const intentOf = (L: Labels, p: Paper): Category | null => {
  const j = L["@intent"].of(p);
  return j < 0 ? null : L["@intent"].cats[j];
};

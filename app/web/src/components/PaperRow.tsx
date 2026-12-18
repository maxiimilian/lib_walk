// A paper in the Topics page's list: title, byline, goal, where the search matched, and its labels as tags.
import { memo } from "react";
import type { Paper, TreeDomain } from "../api";
import { intentOf, intentText, type Labels } from "../lib/labels";
import type { Hit } from "../lib/search";
import { paperPath } from "../lib/slug";
import { componentsOf, nodeTag } from "../lib/topics";
import { openDetails, togglePicked } from "../store";
import { T, fmt } from "../text";
import { Label } from "./Label";

type Props = {
  id: string; p: Paper; L: Labels; tree: TreeDomain[] | null;
  inNode?: string;     // the page's open node: its path is left out of the tags, and it gets none itself
  hideMain: boolean;   // the list is grouped by primary subtopic, so the tag would repeat the heading
  on: boolean; picked: boolean;
  hit?: Hit;           // what the search found
  project?: string; bookmark?: string; inbox?: string;  // names of the highlighted lists and the inbox it is in
  methods?: string;    // the methods the list is grouped or filtered by, joined by "\n": shown with variant and role
};

/** Kept as it is while its own properties stay the same: the list can hold the whole library. */
export const PaperRow = memo(function PaperRow({ id, p, L, tree, inNode, hideMain, on, picked, hit, project, bookmark, inbox, methods }: Props) {
  const intent = intentOf(L, p), about = p.component?.about;
  const meta = [p.byline, p.venue].filter(Boolean).join(" · ");
  return (
    <li className={`${on ? "on" : ""}${picked ? " picked" : ""}`}>
      <a href={paperPath(id)}
        onClick={e => {
          if (e.button !== 0 || e.shiftKey) return;  // Shift+click opens the paper's own URL in a new window
          e.preventDefault();
          if (e.metaKey || e.ctrlKey) { togglePicked(id); return; }  // Cmd/Ctrl+click selects it
          openDetails(id);
        }}>
        <span className="pl-title">{p.title}</span>
        <span className="pl-meta">{meta}</span>
        {p.facets.goal && <span className="pl-goal">{p.facets.goal}</span>}
        {hit && (hit.why.length > 0 || hit.score !== null) && (
          <span className="pl-why">{hit.score !== null && <span className="score" title={T.results.score}>{hit.score.toFixed(2)}</span>}{hit.why.join(" · ")}</span>
        )}
        <span className="pl-tags">
          {inbox && <Label kind="new" title={fmt(T.new.title, { name: inbox })}>{T.new.tag}</Label>}
          {project && <Label kind="project">{project}</Label>}
          {bookmark && <Label kind="bookmark">{bookmark}</Label>}
          {methods && p.methods.filter(m => methods.split("\n").includes(m.name)).map(m =>
            <Label key={m.name} kind="method" title={fmt(T.topics.method_tag, { role: T.paper.roles[m.role] })}>
              {m.name}{m.variant && ` · ${m.variant}`}</Label>)}
          {intent && <Label kind="intent" title={T.topics.intent_tag}>{intentText(intent, p)}</Label>}
          {componentsOf(p).map(x => <Label key={x} kind="comp" title={about ? fmt(T.topics.component_about, { about }) : T.topics.component_tag}>{x}</Label>)}
          {p.topic && [...(hideMain ? [] : [p.topic.subtopic]), ...p.topic.tags].filter(x => x !== inNode).map(x =>
            <Label key={x} kind="topic" title={fmt(x === p.topic!.subtopic ? T.topics.primary_tag : T.topics.tag, { name: x })}>{nodeTag(tree, x, inNode)}</Label>)}
        </span>
      </a>
    </li>
  );
});

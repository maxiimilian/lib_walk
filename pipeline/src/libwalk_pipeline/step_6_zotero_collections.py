"""Step 6: Mirror the topic tree and the model components as collections in Zotero, through the web API (zotero_api.py).

- zotero.topic_collection: the topic tree as collections, a subcollection per domain, inside it one per topic, and
  inside that one per subtopic, holding each paper's parent item under its primary subtopic (step 3c, current names
  as in the app) and, with zotero.include_secondary, under its tags as well, which can be a domain's or a topic's
  collection.
- zotero.component_collection: a subcollection per model component (components.yaml), holding the papers that work on
  it (step 3d, main and secondary component). Papers on no component are not filed.

The collections belong to the pipeline: every run makes them match, creating and deleting subcollections inside them
and moving items between them. Nothing outside them changes: an item keeps every other collection it is in, and
deleting a collection never deletes its items. Both are planned together, since they change the same items. Items
changed in Zotero while a run reads and writes are left for the next run.

  lw step 6 --dry-run   # show what would change
  lw step 6
"""

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json

from libwalk_core.components import current_components, load_components
from libwalk_core.config import COMPONENT_DIR, PAPERS_PATH, TOPIC_DIR, cfg
from libwalk_core.library import current_topics, read_labels
from libwalk_core.topic_tree import SEP, load_tree

from .ignored import ignored


@dataclass
class Mirror:
    """A managed top-level collection: its name, the tree of collections inside it ({name, children}), and each item's
    collections as paths below it ('Domain', 'Domain › Topic', 'Domain › Topic › Subtopic'; items can go anywhere)."""
    name: str
    tree: list[dict]
    wanted: dict[str, set[str]]


@dataclass
class Plan:
    create: list[tuple[str, str]] = field(default_factory=list)  # (path, parent path; "" for the library's top level)
    delete: list[dict] = field(default_factory=list)              # collections, outermost first
    keys: dict[str, str] = field(default_factory=dict)            # path -> key of existing collections
    changes: list[tuple[dict, list[str]]] = field(default_factory=list)  # (item, its new collections; paths for new ones)
    missing: list[str] = field(default_factory=list)              # wanted items not among the library's top items


def plan(mirrors: list[Mirror], colls: list[dict], items: list[dict]) -> Plan:
    """What makes the managed collections match their trees: collections to create and delete, items to move.

    Collections are addressed by path ('Root', 'Root › Topic', 'Root › Topic › Subtopic'); new ones by their path until
    they exist, also in the items' new collection lists."""
    by_parent: dict[str, list[dict]] = {}
    for c in colls:
        by_parent.setdefault(c["data"]["parentCollection"] or "", []).append(c)
    p = Plan()

    def children(path: str) -> list[dict]:
        return by_parent.get(p.keys[path], []) if path in p.keys else []

    def match(path: str, parent_children: list[dict], nodes: list[dict]) -> None:
        """Keep the first existing collection of each name, create the missing ones, delete the rest; then inside."""
        seen = set()
        names = [n["name"] for n in nodes]
        for c in parent_children:
            name = c["data"]["name"]
            if name in names and name not in seen:
                seen.add(name)
                p.keys[f"{path}{SEP}{name}" if path else name] = c["key"]
            elif path:  # at the top level only our own collections are ours to delete
                p.delete.append(c)  # deleting it removes everything inside it
        for n in nodes:
            child = f"{path}{SEP}{n['name']}" if path else n["name"]
            if n["name"] not in seen:
                p.create.append((child, path))
            match(child, children(child), n["children"])

    labels, wanted = set(), {}
    for m in mirrors:
        roots = [c for c in by_parent.get("", []) if c["data"]["name"] == m.name]
        p.delete += roots[1:]  # duplicates of the managed collection
        match("", roots[:1], [{"name": m.name, "children": m.tree}])
        stack = [(m.name, n) for n in m.tree]
        while stack:
            path, n = stack.pop()
            here = path + SEP + n["name"]
            labels.add(here)
            stack += [(here, c) for c in n["children"]]
        for item, labs in m.wanted.items():
            wanted.setdefault(item, set()).update(m.name + SEP + lab for lab in labs)

    # Every collection key under the managed ones, kept or not: items' memberships there are ours to set.
    managed, todo = set(), [p.keys[m.name] for m in mirrors if m.name in p.keys] + [c["key"] for c in p.delete]
    while todo:
        k = todo.pop()
        managed.add(k)
        todo += [c["key"] for c in by_parent.get(k, [])]
    found = set()
    for it in items:
        found.add(it["key"])
        now = list(it["data"].get("collections", []))
        target = sorted(p.keys.get(lab, lab) for lab in wanted.get(it["key"], set()) if lab in labels)
        if {c for c in now if c in managed} != set(target):
            p.changes.append((it, [c for c in now if c not in managed] + target))
    p.missing = sorted({i for i, labs in wanted.items() if labs & labels} - found)
    return p


def mirrors() -> list[Mirror]:
    """The topic tree and the model components, with each parent item's collections (chapters of one book may differ)."""
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    skip = ignored()
    # papers without an item type are not in the database
    parent = {i: p["zotero_key"] for i, p in papers.items() if p.get("item_type") and i not in skip}
    topics, components = {}, {}
    for i, t in current_topics(read_labels(TOPIC_DIR)).items():
        if i in parent:
            topics.setdefault(parent[i], set()).update({t["subtopic"], *(t["tags"] if cfg.zotero.include_secondary else [])})
    for i, k in current_components(read_labels(COMPONENT_DIR)).items():
        if i in parent and k["main"]:
            components.setdefault(parent[i], set()).update([k["main"], *k["secondary"]])
    out = []
    if tree := load_tree():
        leaf = lambda x: {"name": x["name"], "children": []}
        out.append(Mirror(cfg.zotero.topic_collection,
                          [{"name": d["name"], "children": [{"name": t["name"], "children": [leaf(s) for s in t["subtopics"]]}
                                                             for t in d["topics"]]} for d in tree],
                          topics))
    if comps := load_components():
        out.append(Mirror(cfg.zotero.component_collection, [{"name": c["name"], "children": []} for c in comps], components))
    return out


def main(dry_run: bool) -> None:
    from libwalk_core import zotero_api as z

    ms = mirrors()
    if not ms:
        print("No topic tree and no component list; nothing to mirror.")
        return
    if not z.api_key():
        print(f"Skipping: no Zotero API key in {cfg.zotero.api_key_env} (https://www.zotero.org/settings/keys).")
        return
    if not dry_run and not z.key_access().get("write"):
        raise SystemExit("The Zotero API key may not write to the library; allow write access for it.")
    p = plan(ms, z.collections(), z.top_items())

    added = sum(len(set(new) - set(it["data"]["collections"])) for it, new in p.changes)
    removed = sum(len(set(it["data"]["collections"]) - set(new)) for it, new in p.changes)
    for m in ms:
        n = Counter(lab.split(SEP)[0] for labs in m.wanted.values() for lab in labs)
        print(f"'{m.name}': {len(m.wanted)} items; " + "; ".join(f"{k} {v}" for k, v in n.most_common()))
    print(f"{len(p.create)} collections to create, {len(p.delete)} to delete; {len(p.changes)} items to update "
          f"({added} memberships added, {removed} removed).")
    if p.delete:
        print("  deleting:", ", ".join(c["data"]["name"] for c in p.delete[:10]) + (" ..." if len(p.delete) > 10 else ""))
    if p.missing:
        print(f"  {len(p.missing)} items not found online (not synced, or deleted): {p.missing[:8]}")
    if dry_run:
        return

    # Create level by level, so each new collection's parent has a key.
    for depth in range(max((path.count(SEP) for path, _ in p.create), default=-1) + 1):
        level = [(path, parent) for path, parent in p.create if path.count(SEP) == depth]
        keys = z.create_collections([{"name": path.split(SEP)[-1], "parentCollection": p.keys.get(parent, "")}
                                     for path, parent in level])
        p.keys.update({path: k for (path, _), k in zip(level, keys)})
    changes = [(it, [p.keys.get(c, c) for c in cols]) for it, cols in p.changes]
    failed = z.set_item_collections(changes)
    gone = {c["key"] for c in p.delete}  # nothing inside a collection already deleted with its parent
    z.delete_collections([c for c in p.delete if c["data"]["parentCollection"] not in gone])
    print(f"Done: {len(p.create)} collections created, {len(p.delete)} deleted, {len(changes) - len(failed)} items updated"
          + (f"; {len(failed)} changed in Zotero meanwhile, left for the next run" if failed else "") + ".")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    main(parser.parse_args().dry_run)

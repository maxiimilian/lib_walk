"""Step 6: Mirror the topic tree as a collection in Zotero, through the web API (zotero_api.py).

One collection (zotero.collection in the config, at the library's top level) with a subcollection per topic and,
inside it, one per subtopic, holding each paper's parent item under its main subtopic (zotero.include_secondary adds
its secondary subtopics too). Topics come from step 3c under the current tree's names, as in the app.

The collection belongs to the pipeline: every run makes it match the current tree and assignments, creating and
deleting subcollections inside it and moving items between them. Nothing outside it changes: an item keeps every
other collection it is in, and deleting a collection never deletes its items. Items changed in Zotero while a run
reads and writes are left for the next run.

  uv run python step_6_zotero_collections.py --dry-run   # show what would change
  uv run python step_6_zotero_collections.py
"""

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json

from config import PAPERS_PATH, cfg
from library import current_topics
from topic_tree import SEP, load_tree


@dataclass
class Plan:
    root: str | None                      # the managed collection's key; None: to create
    create: list[tuple[str, str]] = field(default_factory=list)  # (path, parent path; "" for the root)
    delete: list[dict] = field(default_factory=list)              # collections, topmost first
    keys: dict[str, str] = field(default_factory=dict)            # path -> key of existing collections
    changes: list[tuple[dict, list[str]]] = field(default_factory=list)  # (item, its new collections; paths for new ones)
    missing: list[str] = field(default_factory=list)              # wanted items not among the library's top items


def plan(tree: list[dict], wanted: dict[str, set[str]], colls: list[dict], items: list[dict], name: str) -> Plan:
    """What makes the managed collection match the tree: collections to create and delete, items to move.

    `wanted`: item key -> subtopic labels ('Topic › Subtopic') it belongs under. Collections are addressed by path
    ('' the root, 'Topic', 'Topic › Subtopic'); new ones by their path until they exist."""
    by_parent: dict[str, list[dict]] = {}
    for c in colls:
        by_parent.setdefault(c["data"]["parentCollection"] or "", []).append(c)
    roots = [c for c in by_parent.get("", []) if c["data"]["name"] == name]
    p = Plan(root=roots[0]["key"] if roots else None)
    if p.root is None:
        p.create.append(("", ""))
    else:
        p.keys[""] = p.root
    p.delete += roots[1:]  # duplicates of the managed collection

    def children(path: str) -> list[dict]:
        return by_parent.get(p.keys[path], []) if path in p.keys else []

    def match(path: str, names: list[str], child_path) -> None:
        """Keep the first existing child of each name, create the missing, delete the rest."""
        seen = set()
        for c in children(path):
            n = c["data"]["name"]
            if n in names and n not in seen:
                seen.add(n)
                p.keys[child_path(n)] = c["key"]
            else:
                p.delete.append(c)  # deleting it removes everything inside it
        p.create += [(child_path(n), path) for n in names if n not in seen]

    match("", [t["name"] for t in tree], lambda n: n)
    for t in tree:
        match(t["name"], [s["name"] for s in t["subtopics"]], lambda n, t=t: t["name"] + SEP + n)
        for s in t["subtopics"]:  # subtopic collections hold items only
            for c in children(t["name"] + SEP + s["name"]):
                p.delete.append(c)

    # Every collection key under the managed one, kept or not: items' memberships there are ours to set.
    managed, todo = set(), [p.root] if p.root else []
    while todo:
        k = todo.pop()
        managed.add(k)
        todo += [c["key"] for c in by_parent.get(k, [])]
    labels = {t["name"] + SEP + s["name"] for t in tree for s in t["subtopics"]}
    found = set()
    for it in items:
        want = {lab for lab in wanted.get(it["key"], set()) if lab in labels}
        found.add(it["key"])
        now = list(it["data"].get("collections", []))
        target = sorted(p.keys.get(lab, lab) for lab in want)  # a path stands for a collection still to create
        if {c for c in now if c in managed} != set(target):
            p.changes.append((it, [c for c in now if c not in managed] + target))
    p.missing = sorted(set(wanted) - found)
    return p


def wanted_labels() -> dict[str, set[str]]:
    """Parent item key -> the subtopics its attachments are assigned to (chapters of one book may differ)."""
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {}
    for i, t in current_topics(papers).items():
        p = papers[i]
        if not p.get("item_type"):  # not in the Zotero database: its key is the attachment's, which has no collections
            continue
        labs = {t["subtopic"], *(t["secondary"] if cfg.zotero.include_secondary else [])}
        out.setdefault(p["zotero_key"], set()).update(labs)
    return out


def main(dry_run: bool) -> None:
    import zotero_api as z

    tree = load_tree()
    if not tree:
        print("No topic tree; nothing to mirror.")
        return
    if not z.api_key():
        print(f"Skipping: no Zotero API key in {cfg.zotero.api_key_env} (https://www.zotero.org/settings/keys).")
        return
    if not dry_run and not z.key_access().get("write"):
        raise SystemExit("The Zotero API key may not write to the library; allow write access for it.")
    wanted = wanted_labels()
    colls, items = z.collections(), z.top_items()
    p = plan(tree, wanted, colls, items, cfg.zotero.collection)

    added = sum(len(set(new) - set(it["data"]["collections"])) for it, new in p.changes)
    removed = sum(len(set(it["data"]["collections"]) - set(new)) for it, new in p.changes)
    print(f"'{cfg.zotero.collection}': {len(wanted)} items under {sum(len(t['subtopics']) for t in tree)} subtopics. "
          f"{len(p.create)} collections to create, {len(p.delete)} to delete; {len(p.changes)} items to update "
          f"({added} memberships added, {removed} removed).")
    if p.delete:
        print("  deleting:", ", ".join(c["data"]["name"] for c in p.delete[:10]) + (" ..." if len(p.delete) > 10 else ""))
    if p.missing:
        print(f"  {len(p.missing)} items not found online (not synced, or deleted): {p.missing[:8]}")
    if dry_run:
        return

    # Create level by level, so each new collection's parent has a key.
    for depth in range(3):
        level = [(path, parent) for path, parent in p.create if (0 if path == "" else path.count(SEP) + 1) == depth]
        if not level:
            continue
        names = [cfg.zotero.collection if path == "" else path.split(SEP)[-1] for path, _ in level]
        keys = z.create_collections([{"name": n, "parentCollection": p.keys.get(parent, "") if path else ""}
                                     for n, (path, parent) in zip(names, level)])
        p.keys.update({path: k for (path, _), k in zip(level, keys)})
    changes = [(it, [p.keys.get(c, c) for c in cols]) for it, cols in p.changes]
    failed = z.set_item_collections(changes)
    # Topmost first, and nothing inside a collection already deleted with its parent.
    gone = {c["key"] for c in p.delete}
    z.delete_collections([c for c in p.delete if c["data"]["parentCollection"] not in gone])
    print(f"Done: {len(p.create)} collections created, {len(p.delete)} deleted, {len(changes) - len(failed)} items updated"
          + (f"; {len(failed)} changed in Zotero meanwhile, left for the next run" if failed else "") + ".")
    per_topic = Counter(lab.split(SEP)[0] for labs in wanted.values() for lab in labs)
    print("  " + "; ".join(f"{t} {n}" for t, n in per_topic.most_common()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    main(parser.parse_args().dry_run)

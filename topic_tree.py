"""The library's topic tree: topics and their subtopics, kept by hand in topic_tree.md.

Format: a '## Topic' heading, an optional line defining it, then one '- Subtopic: definition' line per
subtopic. Lines starting with '#' but not '##' are comments. Step 3c assigns papers to subtopics;
labels are named 'Topic › Subtopic'.
"""

import hashlib
from pathlib import Path

TREE_PATH = Path(__file__).with_name("topic_tree.md")
SEP = " › "


def parse_tree(text: str) -> list[dict]:
    """[{name, definition, subtopics: [{name, definition}]}] from the markdown outline."""
    topics = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("## "):
            topics.append({"name": line[3:].strip(), "definition": "", "subtopics": []})
        elif not line or line.startswith("#") or not topics:
            continue
        elif line.startswith("- "):
            name, _, definition = line[2:].partition(":")
            topics[-1]["subtopics"].append({"name": name.strip(), "definition": definition.strip()})
        else:
            topics[-1]["definition"] = (topics[-1]["definition"] + " " + line).strip()
    for t in topics:
        if not t["subtopics"]:
            raise ValueError(f"Topic '{t['name']}' in {TREE_PATH.name} has no subtopics")
    return topics


def format_tree(topics: list[dict], header: str = "") -> str:
    lines = [header] if header else []
    for t in topics:
        lines += ["", f"## {t['name']}"] + ([t["definition"]] if t["definition"] else [])
        lines += [f"- {s['name']}: {s['definition']}" for s in t["subtopics"]]
    return "\n".join(lines).strip() + "\n"


def load_tree() -> list[dict] | None:
    return parse_tree(TREE_PATH.read_text(encoding="utf-8")) if TREE_PATH.exists() else None


def labels(topics: list[dict]) -> list[str]:
    """'Topic › Subtopic' for every subtopic, in tree order."""
    return [t["name"] + SEP + s["name"] for t in topics for s in t["subtopics"]]


def tree_hash(topics: list[dict]) -> str:
    """Changes whenever a name or definition changes, so step 3c knows which assignments are stale."""
    return hashlib.sha256(format_tree(topics).encode()).hexdigest()[:12]

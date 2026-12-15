"""The app's library from a bundle (mcp_server.load) and its reload when a new bundle arrives."""

import json

import numpy as np

from libwalk_app import mcp_server
from libwalk_core import bundle, components, library, topic_tree


def write_bundle(at, created: str):
    (at / bundle.EMBEDDINGS).mkdir(parents=True)
    paper = {"title": "Fog", "authors": [], "terms": {"goals": [], "methods": [], "data_regimes": []},
             "goal": "Radiation fog (RF) onset.", "contribution": None}
    (at / bundle.PAPERS).write_text(json.dumps({"A": paper, "B": {**paper, "title": "Mist"}}))
    (at / bundle.TOPICS).write_text(json.dumps({"A": {"tree": "t", "primary": "Air › Fog › Radiation fog", "subject": "",
                                                       "fit": "good", "tags": [], "time": "neither"}}))
    (at / bundle.COMPONENTS).write_text("{}")
    np.savez(bundle.embedding_path("goal", at), ids=np.array(["A", "B"]), embedding=np.eye(2, dtype=np.float32))
    (at / bundle.MANIFEST).write_text(json.dumps({"created": created}))


def test_load_and_reload(monkeypatch, tmp_path):
    tree = tmp_path / "topic_tree.yaml"
    tree.write_text("- name: Air\n  topics:\n  - name: Fog\n    subtopics:\n    - name: Radiation fog\n      definition: x\n")
    for module, name in [(topic_tree, "TREE_PATH"), (mcp_server, "TOPIC_TREE_PATH")]:
        monkeypatch.setattr(module, name, tree)
    for module, name, path in [(components, "COMPONENTS_PATH", "none.yaml"), (library, "RENAMES_PATH", "none.json"),
                               (mcp_server, "COMPONENTS_PATH", "none.yaml"), (mcp_server, "RENAMES_PATH", "none.json")]:
        monkeypatch.setattr(module, name, tmp_path / path)
    # As on the server: data/bundle is a link to the bundle published last
    first, second, link = tmp_path / "bundles" / "1", tmp_path / "bundles" / "2", tmp_path / "bundle"
    write_bundle(first, "1")
    link.symlink_to(first)
    monkeypatch.setattr(bundle, "BUNDLE_DIR", link)

    mcp_server.load()
    assert set(mcp_server.papers) == {"A", "B"} and mcp_server.papers["A"]["topic"]["subtopic"] == "Air › Fog › Radiation fog"
    assert mcp_server.papers["B"]["topic"] is None and mcp_server.row["goal"] == {"A": 0, "B": 1}
    assert mcp_server.acronyms.get("RF") == "Radiation fog"
    loaded = mcp_server.version

    write_bundle(second, "2")
    link.unlink()
    link.symlink_to(second)
    assert mcp_server.data_version() != loaded  # what watch() looks at
    tree.write_text(tree.read_text().replace("definition: x", "definition: y"))  # an edit changes it too
    assert mcp_server.data_version() not in (loaded, "")

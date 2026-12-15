"""The files that make the UI installable: served next to index.html, under the names the manifest uses."""

import json
from pathlib import Path

from libwalk_app import server

PUBLIC = Path(__file__).resolve().parents[1] / "web" / "public"


def test_public_files_are_served(monkeypatch):
    monkeypatch.setattr(server, "WEB_DIST", PUBLIC)  # vite copies the folder to dist/ as it is
    monkeypatch.setattr(server, "synced", server.mcp_server.version)  # no library needed
    assert {p.name for p in PUBLIC.iterdir()} == set(server.PUBLIC_FILES)
    client = server.app.test_client()
    for name, mimetype in server.PUBLIC_FILES.items():
        r = client.get(f"/{name}")
        assert r.status_code == 200 and r.mimetype == mimetype and r.headers["Cache-Control"] == "no-cache"
    for icon in json.loads((PUBLIC / "manifest.webmanifest").read_text())["icons"]:
        assert icon["src"].removeprefix("/") in server.PUBLIC_FILES

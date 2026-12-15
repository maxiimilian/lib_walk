import shutil
import subprocess

import pytest

from libwalk_pipeline import sync

VERSION = subprocess.run(["rsync", "--version"], capture_output=True, text=True).stdout if shutil.which("rsync") else ""


@pytest.mark.skipif("protocol version 3" not in VERSION, reason="needs rsync >= 3.1, not openrsync")
def test_rsync_lists_the_files_it_moved(tmp_path):
    (tmp_path / "a" / "sub").mkdir(parents=True)
    (tmp_path / "a" / "one.json").write_text("1")
    (tmp_path / "a" / "sub" / "with space.json").write_text("2")
    args = ("test", "--update", f"{tmp_path / 'a'}/", f"{tmp_path / 'b'}/")
    assert sorted(sync.rsync(*args)) == ["one.json", "sub/with space.json"]  # no directories
    assert sync.rsync(*args) == []
    with pytest.raises(SystemExit):
        sync.rsync("test", f"{tmp_path / 'none'}/", f"{tmp_path / 'b'}/")

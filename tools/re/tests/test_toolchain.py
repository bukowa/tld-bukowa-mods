import hashlib
import zipfile

import pytest

from tldre.toolchain import Tool, ensure


def _tool(tmp_path, sha256=None):
    archive = tmp_path / "tool.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("tool-1/bin/run.exe", "x")
    digest = sha256 or hashlib.sha256(archive.read_bytes()).hexdigest()
    return Tool("tool", archive.as_uri(), digest, "tool-1", "bin/run.exe"), archive


def test_downloads_once(tmp_path):
    tool, archive = _tool(tmp_path)
    root = tmp_path / "root"
    home = ensure(tool, root, lambda _: None)
    assert (home / "bin/run.exe").read_text() == "x"
    assert [p.name for p in root.iterdir()] == ["tool-1"]
    archive.unlink()
    assert ensure(tool, root, lambda _: None) == home


def test_bad_checksum_leaves_nothing(tmp_path):
    tool, _ = _tool(tmp_path, sha256="0" * 64)
    with pytest.raises(RuntimeError, match="checksum"):
        ensure(tool, tmp_path / "root", lambda _: None)
    assert list((tmp_path / "root").iterdir()) == []

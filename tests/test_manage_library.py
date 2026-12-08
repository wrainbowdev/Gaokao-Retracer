import copy
import json
from pathlib import Path
import pytest

from distillr.library import save_library, load_library
from scripts.manage_library import main


def test_manage_library_cli(tmp_path, library, monkeypatch, capsys):
    lib_path = tmp_path / "test_lib.json"
    save_library(lib_path, library)

    # 1. list
    monkeypatch.setattr("sys.argv", ["manage_library.py", "list", str(lib_path)])
    assert main() == 0
    out = capsys.readouterr().out
    assert "experience-001" in out

    # 2. get
    monkeypatch.setattr("sys.argv", ["manage_library.py", "get", str(lib_path), "experience-001"])
    assert main() == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["id"] == "experience-001"

    # 3. update via string
    updated_entry = copy.deepcopy(data)
    updated_entry["title"] = "CLI 修改后的标题"
    monkeypatch.setattr("sys.argv", ["manage_library.py", "update", str(lib_path), json.dumps(updated_entry)])
    assert main() == 0
    lib_after = load_library(lib_path)
    assert lib_after["experiences"][0]["title"] == "CLI 修改后的标题"
    assert lib_after["experiences"][0]["revision"] == 2

    # 4. delete
    monkeypatch.setattr("sys.argv", ["manage_library.py", "delete", str(lib_path), "experience-001"])
    assert main() == 0
    lib_after_del = load_library(lib_path)
    assert len(lib_after_del["experiences"]) == 0

    # 5. delete non-existent
    monkeypatch.setattr("sys.argv", ["manage_library.py", "delete", str(lib_path), "experience-999"])
    assert main() == 1

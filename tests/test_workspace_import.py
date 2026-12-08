"""经验库移动使用合成资料，验证文件安全和失败恢复。"""

from pathlib import Path

import pytest

from distillr.errors import UserError
from distillr.library import load_library, save_library
from distillr.workspace import Workspace


def test_move_preserves_existing_file(tmp_path, library):
    workspace = Workspace(tmp_path / "private")
    source = tmp_path / "same.json"
    existing = workspace.root / "libraries" / source.name
    existing.write_text("已有文件", encoding="utf-8")
    save_library(source, library)
    destination = workspace.move_library(source)
    assert destination != existing
    assert existing.read_text(encoding="utf-8") == "已有文件"
    assert load_library(destination) == library
    assert not source.exists()


def test_move_internal_file_is_unchanged(tmp_path, library):
    workspace = Workspace(tmp_path)
    source = workspace.root / "libraries" / "local.json"
    save_library(source, library)
    assert workspace.move_library(source) == source.resolve()
    assert load_library(source) == library


@pytest.mark.parametrize("link_inside", [False, True])
@pytest.mark.parametrize("target_inside", [False, True])
def test_move_symlink_preserves_target(tmp_path, library, link_inside, target_inside):
    workspace = Workspace(tmp_path / "private")
    directory = workspace.root / "libraries"
    target = (directory if target_inside else tmp_path) / "original.json"
    source = (directory if link_inside else tmp_path) / "link.json"
    save_library(target, library)
    original = target.read_bytes()
    try:
        source.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"当前环境无法创建符号链接：{exc}")

    destination = workspace.move_library(source)

    assert destination.parent == directory.resolve()
    assert destination != target
    assert not destination.is_symlink()
    assert destination.read_bytes() == original
    assert load_library(destination) == library
    assert target.read_bytes() == original
    assert not source.is_symlink()
    assert not source.exists()


def test_move_cannot_remove_source_keeps_complete_copy(tmp_path, library, monkeypatch):
    workspace = Workspace(tmp_path / "private")
    source = tmp_path / "locked.json"
    save_library(source, library)
    original_unlink = Path.unlink

    def deny_source(path, *args, **kwargs):
        if path == source:
            raise PermissionError("合成权限错误")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", deny_source)
    with pytest.raises(UserError, match="源文件未移除"):
        workspace.move_library(source)
    assert source.read_bytes() == (workspace.root / "libraries" / source.name).read_bytes()


def test_copy_failure_keeps_source(tmp_path, library, monkeypatch):
    import distillr.workspace as module
    workspace = Workspace(tmp_path / "private")
    source = tmp_path / "source.json"
    save_library(source, library)

    def fail_copy(incoming, output):
        output.write(b"partial")
        raise OSError("合成磁盘错误")

    monkeypatch.setattr(module.shutil, "copyfileobj", fail_copy)
    with pytest.raises(UserError, match="源文件未移动"):
        workspace.move_library(source)
    assert load_library(source) == library
    assert not list((workspace.root / "libraries").iterdir())

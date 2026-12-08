"""审查问题回归；模型调用均使用明确的离线替身。"""
import copy
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from conftest import FakeClient
from test_ui import qt_app, window
from distillr.errors import UserError
from distillr.library import (load_library, save_library, load_library_snapshot,
                              merge_experiences, merge_libraries)
from distillr.workflows import ContributionSession, consult, extract
from distillr.api import ModelClient, ModelConfig
from distillr.workspace import Workspace
from scripts.package_release import publish_archive


def test_noop_extraction_preserves_revision(library):
    original = copy.deepcopy(library)
    merge_experiences(library, [])
    assert library == original
    merge_experiences(library, copy.deepcopy(library["experiences"]))
    assert library == original


def test_extraction_revision_changes_only_with_content(library, extraction_response):
    person = library["contributors"][0]["id"]
    client = FakeClient({"summary": "没有新经验", "questions": [], "experiences": []})
    result, *_ = extract(client, library, person, text="合成输入")
    assert result == library
    extraction_response["experiences"][0].update(existing_id="experience-001", change_kind="update")
    client.response = extraction_response
    result, *_ = extract(client, library, person, text="合成更新", input_kind="interview")
    assert result["revision"] == library["revision"] + 1


def test_duplicate_merge_unions_mapped_relations(library):
    other = copy.deepcopy(library["experiences"][0])
    other.update(id="experience-002", problem="不同问题", steps=["不同步骤"])
    library["experiences"].append(other)
    library["experiences"][0]["relations"] = [{"type": "supports", "experience_id": other["id"]}]
    second = copy.deepcopy(library)
    second["experiences"][0]["relations"] = []
    result = merge_libraries([library, second], "合并测试")
    assert len(result["experiences"]) == 2
    assert result["experiences"][0]["relations"] == [{"type": "supports", "experience_id": "experience-002"}]


def test_large_library_and_images_rejected_before_read(tmp_path, monkeypatch):
    path = tmp_path / "huge"
    with path.open("wb") as stream:
        stream.truncate(51 * 1024 * 1024)
    def forbidden(*args, **kwargs):
        raise AssertionError("不应全量读取")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    with pytest.raises(UserError, match="50 MB"):
        load_library_snapshot(path)
    client = ModelClient(ModelConfig("dummy"))
    with pytest.raises(UserError, match="8 MB"):
        client.complete_json("json", "test", images=[path])
    with path.open("wb") as stream:
        stream.truncate(8 * 1024 * 1024)
    monkeypatch.setattr("distillr.api.bounded_read", forbidden)
    with pytest.raises(UserError, match="48 MB"):
        client.complete_json("json", "test", images=[path] * 5)


def test_archive_never_overwrites_and_failure_keeps_old(tmp_path, monkeypatch):
    release = tmp_path / "Gaokao-Retracer"
    release.mkdir()
    (release / "Gaokao-Retracer.exe").write_bytes(b"synthetic executable")
    archive = tmp_path / "package.zip"
    publish_archive(release, archive)
    previous = archive.read_bytes()
    with pytest.raises(SystemExit, match="已存在"):
        publish_archive(release, archive)
    assert archive.read_bytes() == previous
    def fail(*args):
        raise OSError("模拟发布失败")
    monkeypatch.setattr("scripts.package_release.os." + ("rename" if os.name == "nt" else "link"), fail)
    with pytest.raises(OSError):
        publish_archive(release, tmp_path / "new.zip")
    assert not (tmp_path / "new.zip").exists()
    assert archive.read_bytes() == previous
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("status", [[], {}, ["processed"]])
def test_invalid_status_preserves_received_response(tmp_path, library, extraction_response, status):
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
        contributor_id=library["contributors"][0]["id"], input_kind="text")
    extraction_response["material_status"] = status
    client = FakeClient(extraction_response)
    with pytest.raises(UserError, match="模型回复已保存"):
        ContributionSession(workspace, state).process(client, text="合成补充")
    saved = list((workspace.root / "sessions").glob("*-rejected-*.json"))
    assert len(saved) == 1
    assert json.loads(saved[0].read_text(encoding="utf-8"))["response"]["material_status"] == status
    assert load_library(path) == library
    assert len(client.calls) == 1


def test_compare_reserves_each_contributor_and_checks_budget(library):
    from distillr.library import add_contributor
    for i in range(5):
        person = add_contributor(library, f"合成贡献者{i}")
        for j in range(3):
            entry = copy.deepcopy(library["experiences"][0])
            entry.update(id=f"experience-{i+2}-{j}", contributor_id=person["id"], title=f"方法{i}-{j}")
            library["experiences"].append(entry)
    selected = {(library["library_id"], c["id"]) for c in library["contributors"]}
    client = FakeClient({})
    # 回答格式有意无效，仅检查调用前的候选集合。
    with pytest.raises(UserError):
        consult(client, [library], [], "数学考试丢分", contributors=selected, compare=True)
    payload = json.loads(client.calls[0][1])
    assert len({c["contributor"]["id"] for c in payload["candidates"]}) == 6
    for e in library["experiences"]:
        e["steps"] = ["长内容" * 4000]
    client.calls.clear()
    with pytest.raises(UserError, match="容量"):
        consult(client, [library], [], "数学考试丢分", contributors=selected, compare=True)
    assert not client.calls


def test_consent_revoked_when_text_or_selection_changes(window):
    from PySide6.QtWidgets import QListWidgetItem
    page = window.contribute_page
    page.send_consent.setChecked(True)
    page.material_text.setPlainText("新的资料")
    assert not page.send_consent.isChecked()
    item = QListWidgetItem("片段")
    page.materials.addItem(item)
    page.send_consent.setChecked(True)
    item.setCheckState(Qt.CheckState.Checked)
    assert not page.send_consent.isChecked()


def test_masked_pending_images_are_replayed(window, tmp_path, monkeypatch):
    from distillr.ui_v2 import contribute_page as module
    page = window.contribute_page
    page.alias.setText("合成测试")
    page.start_contribution()
    original, masked = tmp_path / "original.png", tmp_path / "masked.png"
    from PIL import Image
    for image in (original, masked):
        Image.new("RGB", (10, 10)).save(image)
    state = window.contribution.state
    state.update(materials=[str(original)], pending_material={"images": [str(original)], "summary": "待确认"},
                 sources=[{"images": [str(original)]}])
    page.refresh_materials()
    page.materials.item(0).setCheckState(Qt.CheckState.Checked)
    class MaskDialog:
        def __init__(self, *args):
            self.result = [masked]
        def exec(self):
            return True
    monkeypatch.setattr(module, "BatchImageDialog", MaskDialog)
    page.batch_images()
    assert state["pending_material"]["images"] == [str(masked)]
    assert state["sources"][0]["images"] == [str(masked)]
    state["input_kind"] = "interview"
    client = FakeClient({"summary": "继续确认", "questions": [], "experiences": [], "material_status": "needs_details"})
    window.contribution.process(client, text="合成身份确认")
    assert client.calls[0][2]["images"] == [masked]


def test_switch_session_saves_unsent_input(window, monkeypatch):
    page = window.contribute_page
    page.alias.setText("合成测试")
    page.start_contribution()
    first_id = window.contribution.state["id"]
    page.material_text.setPlainText("第一场未发送资料")
    page.start_contribution()
    first_path = window.workspace.session_path(first_id)
    assert window.workspace.load_session(first_path)["unsent_text"] == "第一场未发送资料"
    second_id = window.contribution.state["id"]
    page.material_text.setPlainText("第二场未发送资料")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(first_path), ""))
    page.resume_contribution()
    assert window.workspace.load_session(window.workspace.session_path(second_id))["unsent_text"] == "第二场未发送资料"
    assert page.material_text.toPlainText() == "第一场未发送资料"


def test_editor_and_split_reject_external_modifications(window, tmp_path, library, monkeypatch):
    from distillr.ui_v2 import library_page as module
    path = tmp_path / "library.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    page = window.library_page
    page.show_entry_editor("experience-001")
    errors = []
    def guarded(fn):
        try:
            fn()
        except UserError as exc:
            errors.append(str(exc))
    monkeypatch.setattr(window, "guarded", guarded)
    external = copy.deepcopy(library)
    external["experiences"][0]["steps"] = ["外部修改"]
    save_library(path, external)
    # 使用编辑器实际保存回调。
    page.entry_editor_widget.on_save(copy.deepcopy(library["experiences"][0]))
    assert errors and load_library(path) == external
    class SplitDialog:
        def __init__(self, libraries, *a, **kw):
            from distillr.library import split_library
            source = libraries[library["library_id"]][1]
            new, updated = split_library(source, {"experience-001"}, "新库", remove_from_source=True)
            self.result = (new, updated, True, library["library_id"])
        def exec(self):
            external["title"] = "再次外部修改"
            save_library(path, external)
            return True
    monkeypatch.setattr(module, "SplitLibraryDialog", SplitDialog)
    page.split_library_dialog()
    assert len(errors) == 2 and load_library(path) == external


def test_concurrent_writers_only_one_commits(tmp_path, library):
    path = tmp_path / "library.json"
    save_library(path, library)
    _, expected = load_library_snapshot(path)
    worker = tmp_path / "writer.py"
    worker.write_text('''import os, sys, time
from pathlib import Path
from distillr.library import load_library, save_library
from distillr.errors import UserError
path, expected, title, gate = sys.argv[1:]
data = load_library(Path(path)); data["title"] = title
while not Path(gate).exists(): time.sleep(.01)
replace = os.replace
def slow_replace(*args):
    time.sleep(.4)
    return replace(*args)
os.replace = slow_replace
try:
    save_library(Path(path), data, expected=expected, check_conflict=True)
except UserError:
    sys.exit(3)
''', encoding="utf-8")
    gate = tmp_path / "go"
    processes = [subprocess.Popen([sys.executable, str(worker), str(path), expected, str(i), str(gate)]) for i in range(2)]
    gate.touch()
    assert sorted(p.wait(timeout=20) for p in processes) == [0, 3]
    assert load_library(path)["title"] in {"0", "1"}


@pytest.mark.parametrize("pages,archive_root,success", [(5, "Gaokao-Retracer", True), (4, "Gaokao-Retracer", False), (5, "Distillr", False)])
def test_completion_audit_current_artifact_contract(tmp_path, pages, archive_root, success):
    """合成审计证据仅测试审计规则，不代表实际成品验收。"""
    from scripts.audit_completion import audit_package
    from distillr import __version__
    release = tmp_path / "dist/build/Gaokao-Retracer"
    release.mkdir(parents=True)
    exe = release / "Gaokao-Retracer.exe"
    exe.write_bytes(b"synthetic executable for audit unit test")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    archive = tmp_path / "dist/package.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.write(exe, f"{archive_root}/Gaokao-Retracer.exe")
        bundle.writestr(f"{archive_root}/study-experience/SKILL.md", "synthetic skill")
        bundle.writestr(f"{archive_root}/study-experience/references/library.schema.json", "{}")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": __version__, "executable_sha256": digest,
        "archive": archive.name, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "secret_scan": "passed", "private_materials_check": "passed"}), encoding="utf-8")
    work = tmp_path / "work"
    (work / "package-final").mkdir(parents=True)
    (work / "package-final/native.json").write_text(json.dumps({"success": True, "version": __version__,
        "platform": "windows", "pages_rendered": pages, "pdf_fragments": 40,
        "credentials": {"success": True, "roundtrip": True, "removed": True, "real_key_used": False}}), encoding="utf-8")
    (work / "package-final/process.json").write_text(json.dumps({"exit_code": 0, "executable_sha256": digest}), encoding="utf-8")
    checks = []
    def require(condition, name):
        assert condition, name
        checks.append(name)
    if success:
        audit_package(tmp_path, work, release, manifest, require)
        assert len(checks) == 6
    else:
        with pytest.raises((AssertionError, KeyError)):
            audit_package(tmp_path, work, release, manifest, require)

"""核对最小功能模拟证据与最终分发文件是否属于同一版本；不调用模型。"""
import hashlib
import argparse
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from distillr import __version__
from distillr.library import LIBRARY_SCHEMA, load_library, read_json, atomic_json


def audit_package(root, work, release_dir, manifest_path, require):
    """独立核对当前成品，便于在独立构建目录验证相同规则。"""
    native = read_json(work / "package-final/native.json")
    process = read_json(work / "package-final/process.json")
    require(native["success"] and native["version"] == __version__ and native["platform"] == "windows"
            and native["pages_rendered"] == 5 and native["pdf_fragments"] == 40 and process["exit_code"] == 0,
            "当前成品的 Windows 窗口、PDF 和正常退出通过")
    credentials = native["credentials"]
    require(credentials["success"] and credentials["roundtrip"] and credentials["removed"] and not credentials["real_key_used"],
            "当前成品的凭据虚拟值读写删除通过")
    exe_hash = hashlib.sha256((root / release_dir / "Gaokao-Retracer.exe").read_bytes()).hexdigest()
    manifest = read_json(root / manifest_path)
    require(manifest["version"] == __version__ and exe_hash == process["executable_sha256"] == manifest["executable_sha256"],
            "被测成品与最终分发程序哈希相同")
    archive = root / "dist" / manifest["archive"]
    require(hashlib.sha256(archive.read_bytes()).hexdigest() == manifest["sha256"]
            and manifest["secret_scan"] == "passed" and manifest["private_materials_check"] == "passed",
            "分发包哈希、密钥残留与私有素材检查通过")
    with zipfile.ZipFile(archive) as bundle:
        require(hashlib.sha256(bundle.read("Gaokao-Retracer/Gaokao-Retracer.exe")).hexdigest() == exe_hash,
                "压缩包内程序与已验证程序一致")
        require("Gaokao-Retracer/study-experience/SKILL.md" in bundle.namelist()
                and "Gaokao-Retracer/study-experience/references/library.schema.json" in bundle.namelist(),
                "分发包含通用 skill 与共享数据规范")


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, default=Path(".codex-work/minimal-simulation"))
    parser.add_argument("--release-dir", type=Path, default=Path("dist/Gaokao-Retracer"))
    parser.add_argument("--manifest", type=Path, default=Path("dist/release-manifest.json"))
    args = parser.parse_args()
    work = root / args.work_dir
    checks = []
    def require(condition, name):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
    try:
        results = ET.parse(work / "tests.xml").getroot()
        cases = results.findall(".//testcase")
        require(len(cases) >= 79 and all(not any(c.find(tag) is not None for tag in ("failure", "error", "skipped")) for c in cases),
                "全套功能测试无失败、错误或跳过")
        names = [case.attrib["name"] for case in cases]
        for prefix in (
            "test_text_interview_export_reload_and_multi_library_consult",
            "test_image_preview_mask_and_import_preserve_original",
            "test_pdf_import_from_sample_is_local_and_preserves_pdf",
            "test_failed_consult_can_resume_without_automatic_retry",
            "test_local_edit_delete_reload_and_reexport",
            "test_json_edit_and_delete_commands_save_valid_library",
            "test_settings_credential_buttons_use_adapter_without_plaintext",
            "test_same_interview_answer_for_different_questions_is_not_duplicate",
            "test_explicit_interview_confirmation_resolves_old_attribution",
            "test_invented_citation_is_rejected",
            "test_atomic_save_conflict_keeps_other_edit",
            "test_page_headings_and_year_fit_minimum_window",
        ):
            require(any(name.startswith(prefix) for name in names), "关键场景：" + prefix)
        require(sum(name.startswith("test_all_declared_domains_have_minimal_cited_response") for name in names) == 6,
                "六个已确认业务主题均已模拟")
        require(sum(name.startswith("test_old_consult_answer_is_not_reused_after_source_changes") for name in names) == 3,
                "删除、修订和切换来源均隔离旧建议")
        native_cases = ET.parse(work / "native-qt-tests.xml").getroot().findall(".//testcase")
        require(len(native_cases) >= 8 and all(c.find("failure") is None and c.find("error") is None for c in native_cases),
                "原生 Windows Qt 连续场景通过")
        layout = ET.parse(work / "native-layout-tests.xml").getroot().findall(".//testcase")
        require(len(layout) == 1 and layout[0].find("failure") is None and layout[0].find("error") is None,
                "原生最小窗口布局通过")
        protocol = read_json(work / "http/report.json")
        require(protocol["success"] and protocol["external_calls"] == 0 and len(protocol["checks"]) == 8,
                "真实本机 HTTP 协议与完整工作流通过")
        load_library(work / "http/exported.json")
        require(read_json(root / "skills/study-experience/references/library.schema.json") == LIBRARY_SCHEMA,
                "共享数据规范与程序当前契约一致")
        audit_package(root, work, args.release_dir, args.manifest, require)
        live = read_json(root / ".codex-work/live-smoke/report.json")
        require(live["success"] and live["attempts"] == 3 and live["usage"]["calls"] == 3
                and live["usage"]["total_tokens"] == 3332,
                "真实 DeepSeek 最小联调成功且未增加既有调用预算")
        report = {"success": True, "version": __version__, "checks": checks, "test_count": len(cases)}
    except (AssertionError, KeyError, OSError, ValueError) as exc:
        report = {"success": False, "version": __version__, "checks": checks,
                  "error": str(exc) if isinstance(exc, AssertionError) else "证据文件缺失或格式不符。"}
    atomic_json(work / "completion-audit.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

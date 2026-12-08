"""经验库维护管理命令行工具：支持查询、更新和删除经验条目。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from distillr.errors import UserError
from distillr.library import delete_experience, load_library_snapshot, save_library, update_experience


def cmd_list(args: argparse.Namespace) -> int:
    path = Path(args.library)
    data, _ = load_library_snapshot(path)
    exps = data.get("experiences", [])
    print(f"经验库 [{data.get('title', '')}] 共有 {len(exps)} 条经验：")
    for e in exps:
        cid = e.get("contributor_id", "")
        print(f" - [{e.get('id')}] (v{e.get('revision')}, {e.get('review', {}).get('status', 'draft')}) "
              f"[{e.get('topic')}] {e.get('title', '')} (贡献者: {cid})")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    path = Path(args.library)
    data, _ = load_library_snapshot(path)
    eid = args.experience_id
    match = next((e for e in data.get("experiences", []) if e.get("id") == eid), None)
    if not match:
        print(f"错误：未找到 ID 为 '{eid}' 的经验。", file=sys.stderr)
        return 1
    print(json.dumps(match, ensure_ascii=False, indent=2))
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    path = Path(args.library)
    data, expected = load_library_snapshot(path)
    entry_arg = args.entry
    entry_path = Path(entry_arg)
    if entry_path.is_file():
        entry_data = json.loads(entry_path.read_text(encoding="utf-8-sig"))
    else:
        entry_data = json.loads(entry_arg)

    if not isinstance(entry_data, dict):
        print("错误：待更新条目必须是 JSON 对象。", file=sys.stderr)
        return 1

    updated_lib = update_experience(data, entry_data, preserve_evidence=not args.no_preserve_evidence)
    save_library(path, updated_lib, expected=expected, check_conflict=True)
    print(f"成功更新经验 [{entry_data.get('id')}] 并保存至 {path}。")
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    path = Path(args.library)
    data, expected = load_library_snapshot(path)
    eid = args.experience_id
    updated_lib = delete_experience(data, eid)
    save_library(path, updated_lib, expected=expected, check_conflict=True)
    print(f"成功删除经验 [{eid}] 并保存至 {path}。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Distillr 经验库维护管理工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    p_list = subparsers.add_parser("list", help="列出经验库中的所有经验")
    p_list.add_argument("library", help="经验库 JSON 文件路径")
    p_list.set_defaults(func=cmd_list)

    # get
    p_get = subparsers.add_parser("get", help="查看单条经验详细内容")
    p_get.add_argument("library", help="经验库 JSON 文件路径")
    p_get.add_argument("experience_id", help="经验 ID，如 experience-001")
    p_get.set_defaults(func=cmd_get)

    # update
    p_update = subparsers.add_parser("update", help="更新经验库中的单条经验")
    p_update.add_argument("library", help="经验库 JSON 文件路径")
    p_update.add_argument("entry", help="单条经验 JSON 文件路径或 JSON 字符串")
    p_update.add_argument("--no-preserve-evidence", action="store_true", help="不保留原条目的已有证据")
    p_update.set_defaults(func=cmd_update)

    # delete
    p_delete = subparsers.add_parser("delete", help="从经验库中删除单条经验")
    p_delete.add_argument("library", help="经验库 JSON 文件路径")
    p_delete.add_argument("experience_id", help="经验 ID，如 experience-001")
    p_delete.set_defaults(func=cmd_delete)

    args = parser.parse_args()
    try:
        return args.func(args)
    except UserError as exc:
        print(f"操作失败：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"意外错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

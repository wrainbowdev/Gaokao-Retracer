"""无需模型的经验库校验工具。"""
import argparse

from distillr.errors import UserError
from distillr.library import load_library
from distillr.privacy import scan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("library", type=__import__("pathlib").Path)
    args = parser.parse_args()
    try:
        data = load_library(args.library)
        findings = scan(data)
        print(f"结构和引用校验通过：{len(data['contributors'])} 位贡献者，{len(data['experiences'])} 条经验。")
        print(f"自动检查发现 {len(findings)} 处隐私线索；这不替代人工隐私核对。")
        for finding in findings:
            print(f"{finding.kind}：{finding.location}")
        return 0
    except UserError as exc:
        print(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

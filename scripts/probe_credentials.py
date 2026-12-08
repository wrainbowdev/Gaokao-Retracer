"""使用独立命名空间的非秘密测试值检查 Windows 原生凭据，不接触真实密钥。"""
import argparse
from pathlib import Path

from distillr.library import atomic_json
from distillr.workspace import CredentialStore


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = CredentialStore.probe()
    atomic_json(args.report, report)
    print(__import__("json").dumps(report, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

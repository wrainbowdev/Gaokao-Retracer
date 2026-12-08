"""将程序实际使用的契约输出为 agent 可独立使用的标准 JSON Schema。"""
import json
from pathlib import Path

from distillr.library import LIBRARY_SCHEMA

if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "skills/study-experience/references/library.schema.json"
    target.write_text(json.dumps(LIBRARY_SCHEMA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已导出统一 JSON Schema。")

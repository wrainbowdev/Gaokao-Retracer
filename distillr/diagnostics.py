"""可导出的结构化诊断：只记录受控元数据，不记录正文、密钥或路径。"""
import json
import threading
from pathlib import Path
from . import __version__
from .library import now

class Diagnostics:
    def __init__(self, root):
        self.path = Path(root) / "logs" / "events.jsonl"
        self.lock = threading.Lock()

    def event(self, event, **values):
        allowed = {"code", "kind", "existing", "basis", "change", "resolved_type",
                   "images", "round", "questions", "entries", "status", "calls",
                   "prompt_tokens", "completion_tokens", "error_type", "http_status"}
        row = {"time": now(), "version": __version__, "event": event}
        row.update({k: v for k, v in values.items() if k in allowed and isinstance(v, (int, bool))})
        # 字符串值只接受固定枚举或代码，不把第三方异常正文送进日志。
        enums = {"code": {"attribution_flag_ignored", "model_error", "operation_failed", "completed", "manual", "budget", "covered", "invalid_entry_fields", "invalid_existing_id", "invalid_change", "invalid_schema"},
                 "kind": {"text", "interview"}, "basis": {"first-person", "second-hand", "uncertain"},
                 "change": {"supplement", "correction", "conflict"}, "resolved_type": {"bool", "str", "int", "NoneType"}}
        for k, options in enums.items():
            if values.get(k) in options:
                row[k] = values[k]
        fields = values.get("fields")
        field_names = {"topic", "subjects", "title", "problem", "context", "steps", "rationale",
                       "observed_outcome", "limitations", "basis", "evidence_summary", "open_questions"}
        if isinstance(fields, list) and all(isinstance(f, str) and f in field_names for f in fields):
            row["fields"] = fields
        try:
            with self.lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > 2_000_000:
                    self.path.replace(self.path.with_suffix(".previous.jsonl"))
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass  # 日志失败不应使已完成的模型请求被重复发送。

    def text(self):
        try:
            return self.path.read_text(encoding="utf-8") if self.path.exists() else "暂无诊断记录。"
        except OSError:
            return "暂时无法读取诊断记录。"

    def export(self, destination):
        with self.lock:
            previous = self.path.with_suffix(".previous.jsonl")
            payload = "".join(p.read_text(encoding="utf-8") for p in (previous, self.path) if p.exists())
        Path(destination).write_text(payload, encoding="utf-8")

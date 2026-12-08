"""仅用于功能模拟的本机 OpenAI 兼容服务，不访问外部网络或真实模型。

响应由显式规则和合成资料生成，只验证程序流程，不代表 AI 理解或回答质量。
"""

from __future__ import annotations

import argparse
import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from distillr.library import atomic_json, read_json

TEST_KEY = "offline-simulation-only"
TEST_MODEL = "offline-simulation"


def model_reply(system: str, payload: dict, image_count: int) -> dict:
    if "你在整理贡献者经验" in system:
        text = payload.get("material", "")
        previous = payload.get("existing_experiences", [])
        interview = payload.get("input_kind") == "interview"
        if interview and not previous:
            return {"summary": "离线模拟：已记录访谈回答。", "questions": ["能描述一次具体做法吗？"], "experiences": []}
        topic = "time-management" if any(word in text for word in ("作业", "时间", "安排")) else "study-method"
        entry = {"topic": topic, "subjects": ["数学"] if topic == "study-method" else [],
            "title": "离线模拟：分析数学失分" if topic == "study-method" else "离线模拟：记录任务耗时",
            "problem": "数学考试失分" if topic == "study-method" else "作业太多，时间安排不过来",
            "context": {"stage": "高三", "baseline": "90/150" if topic == "study-method" else None,
                        "goal": "找到可以调整的学习环节", "constraints": []},
            "steps": ["按概念、计算和时间分配归类失分"] if topic == "study-method" else ["记录几天各项作业耗时，再安排优先顺序"],
            "rationale": None, "observed_outcome": None,
            "limitations": ["合成功能模拟条目，不是真实学习经验，不应作为学习依据。"],
            "basis": "first-person", "evidence_summary": "合成模型响应，用于检查经验提炼和文件流程。",
            "open_questions": []}
        if image_count and "尚未指定" in payload.get("speaker_hint", ""):
            entry["basis"] = "uncertain"
            entry["open_questions"] = ["[归属] 请确认片段中的哪些发言是你本人的。"]
        if interview and previous:
            old = previous[-1]
            if any(word in text for word in ("删除", "删掉", "作废", "不要了")):
                return {"summary": "离线模拟：已删除指定经验。", "questions": [],
                        "experiences": [], "deleted_ids": [old["id"]]}
            for key in ("topic", "subjects", "title", "problem", "context", "steps", "rationale", "limitations"):
                entry[key] = copy.deepcopy(old[key])
            entry.update(existing_id=old["id"], change_kind="update")
            entry["observed_outcome"] = "合成模拟：执行后更清楚主要失分原因。"
            if "确认" in text and "本人" in text:
                entry["resolved_attribution"] = True
                entry["change_kind"] = "correction"
        return {"summary": "离线模拟：整理了一条经验草稿。",
                "questions": ["执行了多久，实际观察到了什么变化？"] if not interview else [],
                "experiences": [entry]}

    question = payload.get("question", "")
    history = payload.get("history", [])
    known = " ".join(item.get("text", "") for item in history if item.get("role") == "user") + question
    admissions = any(word in question for word in ("志愿", "专业", "院校", "录取"))
    if admissions:
        topic = "college-application"
    elif any(word in question for word in ("心态", "压力", "自责")):
        topic = "mindset"
    elif "选科" in question:
        topic = "subject-selection"
    elif any(word in question for word in ("学习规划", "复习计划", "阶段计划")):
        topic = "study-planning"
    elif any(word in question for word in ("作业", "时间安排")):
        topic = "time-management"
    else:
        topic = "study-method"
    skip = "跳过" in question or "临时建议" in question or "先按" in question
    if not skip and not admissions and not any(word in known for word in ("高三", "90", "150", "18点", "计算")):
        questions = (["目前高几，近期数学分数和满分是多少？", "主要失分环节及可用学习时间是什么？"]
                     if topic == "study-method" else ["每天可用于作业的时间是多少，通常几点睡？", "哪科或哪个环节最耗时？"])
        return {"action": "ask", "topic": topic, "intro": "离线模拟：先补充最影响安排的两个情况。",
                "questions": questions, "sections": []}
    sections = []
    candidates = payload.get("candidates", [])
    used_people = set()
    for candidate in candidates:
        person = candidate["contributor"]
        identity = (candidate["key"].split("/")[0], person["id"])
        if identity in used_people:
            continue
        if candidate["experience"]["topic"] != topic and payload.get("mode") != "比较指定来源":
            continue
        used_people.add(identity)
        sections.append({"text": "离线模拟：" + person["alias"] + "的条目提供了一个可比较的方法：" +
                         "；".join(candidate["experience"]["steps"]), "source_ids": [candidate["key"]]})
    if topic == "time-management":
        suggestion = "离线模拟：先记录实际耗时；一周内为卡题设临时上限，留出复习和休息时间，无法全部容纳的任务与老师沟通。心态上先区分任务超量和对自己的苛责，用小目标记录完成情况，不因做不完就否定自己。"
    elif topic == "mindset":
        suggestion = "离线模拟：把本周目标缩小到一件可执行的事，记录完成情况；需要时与信任的师长沟通，不将单次失利当成对自己的评价。这里只提供一般学习心态支持。"
    elif topic == "subject-selection":
        suggestion = "离线模拟：比较兴趣、实际学科体验和投入时间，记录取舍；对具体专业及选科要求自行查询核对，不把学长个人偏好当通用结论。"
    elif topic == "study-planning":
        suggestion = "离线模拟：按阶段目标分解为一周可执行的小任务，保留复盘时间，观察实际耗时再调整。"
    elif admissions:
        suggestion = "离线模拟：可比较学长当时的考虑因素；此处不能提供当年招生事实或录取保证。"
    else:
        suggestion = "离线模拟：先选一个失分类型做一周观察，再根据记录调整；缺少资料支持的部分属于综合建议。"
    sections.append({"text": suggestion, "source_ids": []})
    return {"action": "answer", "topic": topic, "intro": "这是合成响应，只用于体验程序流程。",
            "questions": [], "sections": sections}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--state-dir", type=Path, required=True)
    args = parser.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    state = {"kind": "offline-simulation", "external_calls": 0, "requests": [], "ready": False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, status, value):
            body = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/v1/models":
                return self.respond(404, {"error": "offline endpoint not found"})
            return self.respond(200, {"data": [{"id": TEST_MODEL, "input_modalities": ["text", "image"]}]})

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                return self.respond(404, {"error": "offline endpoint not found"})
            if self.headers.get("Authorization") != "Bearer " + TEST_KEY:
                return self.respond(401, {"error": "only the documented non-secret test key is accepted"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 20 * 1024 * 1024 or length < 1:
                    return self.respond(400, {"error": "invalid offline body size"})
                request = json.loads(self.rfile.read(length))
                system = request["messages"][0]["content"]
                content = request["messages"][1]["content"]
                image_count = sum(part.get("type") == "image_url" for part in content) if isinstance(content, list) else 0
                text = content[0]["text"] if isinstance(content, list) else content
                payload = json.loads(text)
                with lock:
                    control_path = args.state_dir / "control.json"
                    control = read_json(control_path) if control_path.exists() else {}
                    fault = control.pop("fault_once", None)
                    if fault:
                        atomic_json(control_path, control)
                    state["requests"].append({"mode": "contribute" if "你在整理贡献者经验" in system else "consult",
                        "images": image_count, "fault": fault,
                        "source_keys": [c["key"] for c in payload.get("candidates", [])]})
                    atomic_json(args.state_dir / "gateway-report.json", state)
                if fault:
                    return self.respond(int(fault), {"error": "deliberate offline fault"})
                response = model_reply(system, payload, image_count)
                return self.respond(200, {"choices": [{"finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(response, ensure_ascii=False)}}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})
            except (KeyError, TypeError, ValueError):
                return self.respond(400, {"error": "invalid offline request"})

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    state["ready"] = True
    state["base_url"] = f"http://127.0.0.1:{server.server_port}/v1"
    atomic_json(args.state_dir / "gateway-report.json", state)
    print(json.dumps({"base_url": state["base_url"], "model": TEST_MODEL,
                      "key": "offline-simulation-only (non-secret)", "external_calls": 0}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        state["ready"] = False
        atomic_json(args.state_dir / "gateway-report.json", state)


if __name__ == "__main__":
    main()

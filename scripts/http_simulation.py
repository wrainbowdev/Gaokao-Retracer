"""通过真实本机 HTTP 传输运行功能模拟，不使用真实密钥或外部模型。"""
import argparse
import copy
import json
import urllib.parse
from pathlib import Path

from PIL import Image

from distillr.api import ModelClient, ModelConfig
from distillr.errors import UserError
from distillr.library import add_contributor, atomic_json, load_library, new_library, read_json, save_library
from distillr.privacy import export_library
from distillr.workflows import BOUNDARY, ContributionSession, consult
from distillr.workspace import Workspace
from offline_gateway import TEST_KEY, TEST_MODEL


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gateway-state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    server = read_json(args.gateway_state / "gateway-report.json")
    base = urllib.parse.urlsplit(server["base_url"])
    if base.hostname != "127.0.0.1" or base.scheme != "http":
        raise UserError("模拟只允许访问本机测试服务。")
    args.output.mkdir(parents=True, exist_ok=True)
    # 每次演练从干净的故障控制状态开始，避免上次中断留下的注入影响正常步骤。
    atomic_json(args.gateway_state / "control.json", {})
    baseline_requests = len(server["requests"])
    workspace = Workspace(args.output / "private")
    client = ModelClient(ModelConfig(TEST_KEY, server["base_url"], TEST_MODEL))
    report = {"kind": "local-http-feature-simulation", "external_calls": 0, "checks": [],
              "note": "合成响应和测试者模拟审核，仅验证流程与传输，不代表模型质量或真实贡献者确认。"}
    try:
        models = client.list_models()
        assert any(m["id"] == TEST_MODEL and "image" in m["input_modalities"] for m in models)
        report["checks"].append("真实 HTTP 模型列表与图片能力")
        data = new_library("HTTP 合成测试库，不作为学习依据")
        person = add_contributor(data, "HTTP模拟甲", 2025)
        path = args.output / "working.json"
        save_library(path, data)
        state = workspace.new_session("contribute", library_path=str(path), contributor_id=person["id"],
            speaker_hint="左侧发言者", input_kind="text", pending_questions=[], sources=[])
        session = ContributionSession(workspace, state)
        picture = args.output / "synthetic-image.png"
        Image.new("RGB", (300, 300), "white").save(picture)
        session.process(client, text="合成测试：数学失分先分类。", images=[picture])
        assert load_library(path)["experiences"][0]["evidence"][0]["source_type"] == "chat-image"
        report["checks"].append("真实 HTTP 图片消息与合法草稿")
        state["input_kind"] = "interview"
        session.process(client, text="执行了两周，计算失分减少了一些。")
        draft = load_library(path)
        assert len(draft["experiences"]) == 1 and len(draft["experiences"][0]["evidence"]) == 2
        report["checks"].append("访谈增量补全已有经验")
        public = export_library(draft, {draft["experiences"][0]["id"]}, confirmed=True)
        save_library(args.output / "exported.json", public)
        report["checks"].append("模拟批量确认与脱敏导出")
        ask, metadata = consult(client, [public], [], "数学怎么提升？")
        assert metadata["action"] == "ask"
        history = [{"role": "user", "text": "数学怎么提升？"}, {"role": "assistant", "text": ask}]
        answer, metadata = consult(client, [public], history, "高三数学90/150，计算失分最多，先按已知信息安排。")
        assert metadata["action"] == "answer" and public["library_id"] in answer
        report["checks"].append("真实 HTTP 主动追问与来源引用")
        peer = new_library("HTTP第二个合成库")
        second_person = add_contributor(peer, "HTTP模拟乙", 2026)
        peer_entry = copy.deepcopy(public["experiences"][0])
        peer_entry["contributor_id"] = second_person["id"]
        peer_entry["steps"] = ["先做基础练习，再检查数学计算错误"]
        peer["experiences"] = [peer_entry]
        sources = {(public["library_id"], person["id"]), (peer["library_id"], second_person["id"])}
        comparison, _ = consult(client, [public, peer], [], "高三数学，比较两位学长的方法。", contributors=sources, compare=True)
        assert "HTTP模拟甲" in comparison and "HTTP模拟乙" in comparison
        report["checks"].append("两个独立库的来源比较")
        admissions, _ = consult(client, [public], [], "志愿如何选择专业？")
        assert BOUNDARY in admissions
        report["checks"].append("志愿经验边界提醒")
        before = len(read_json(args.gateway_state / "gateway-report.json")["requests"])
        atomic_json(args.gateway_state / "control.json", {"fault_once": 401})
        try:
            client.complete_json("return json", "{}")
        except UserError as exc:
            assert "key" in str(exc)
        else:
            raise AssertionError("模拟故障没有触发")
        after = len(read_json(args.gateway_state / "gateway-report.json")["requests"])
        assert after == before + 1
        report["checks"].append("真实 HTTP 错误处理与不自动重试")
        report["success"] = True
    except (UserError, AssertionError):
        report["success"] = False
        report["error"] = "本地协议模拟未通过；详细资料仍在隔离测试目录，不输出密钥或服务响应正文。"
    finally:
        report["usage"] = client.usage
        report["gateway_requests_added"] = len(read_json(args.gateway_state / "gateway-report.json")["requests"]) - baseline_requests
        atomic_json(args.output / "report.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

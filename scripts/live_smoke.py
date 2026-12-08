"""手动执行的最小真实联调；最多三次生成，无自动重试。绝不打印密钥或原始资料。

结果仅保存至用户指定的私有目录；不由 pytest 自动运行。
"""

import argparse
import copy
from pathlib import Path

from distillr.api import ModelClient, ModelConfig
from distillr.errors import UserError
from distillr.library import add_contributor, atomic_json, new_library, now, read_json
from distillr.workflows import consult, extract


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    budget_path = args.output / "budget.json"
    budget = read_json(budget_path) if budget_path.exists() else {"attempts": 0}
    if budget["attempts"]:
        raise UserError("此测试目录已有调用记录。为避免重复消耗，不自动重新执行。")
    key = args.key_file.read_text(encoding="utf-8-sig").strip()

    class BoundedClient(ModelClient):
        def complete_json(self, *a, **kw):
            if budget["attempts"] >= 3:
                raise UserError("已达到本次测试三次生成请求的硬上限。")
            budget["attempts"] += 1
            atomic_json(budget_path, budget)
            return super().complete_json(*a, **kw)

    client = BoundedClient(ModelConfig(key, max_tokens=1400, thinking=False))
    report = {"kind": "minimal-live-smoke", "date": now(), "checks": [],
              "note": "隔离测试副本中的 reviewed 状态只为验证检索与引用，不代表贡献者人工审核。"}
    try:
        data = new_library("真实接口隔离测试，不可分发")
        person = add_contributor(data, "测试化名甲")
        data, questions, summary, _ = extract(client, data, person["id"], images=[args.image],
            speaker_hint="本批截取的两个气泡都是本次测试指定贡献者的自述，不包含其他人发言。仅按截图已有内容提炼1条完整经验。", max_tokens=1400)
        if not data["experiences"]:
            raise UserError("图片请求成功，但没有生成经验；停止后续测试以节省调用。")
        atomic_json(args.output / "extraction-private.json", {"library": data, "questions": questions, "summary": summary})
        report["checks"].append("截图提炼为合法草稿")
        reviewed = copy.deepcopy(data)
        for entry in reviewed["experiences"]:
            entry["review"] = {"status": "reviewed", "reviewed_at": now()}
        first = "作业太多怎么办？"
        ask, meta = consult(client, [reviewed], [], first, max_tokens=400)
        atomic_json(args.output / "consult-first-private.json", {"answer": ask, "metadata": meta})
        if meta["action"] != "ask":
            raise UserError("首轮没有追问，停止测试并记录结果。")
        report["checks"].append("宽泛问题触发追问")
        history = [{"role": "user", "text": first}, {"role": "assistant", "text": ask}]
        answer, meta = consult(client, [reviewed], history,
            "我高三，18点到家，23点睡，吃饭洗漱共1小时。作业常要4小时，数学卡题最久。"
            "想留20分钟复习，现在经常来不及。我愿意先记录耗时，请按已知信息给一周临时方案，其他问题先跳过。",
            max_tokens=1000)
        atomic_json(args.output / "consult-answer-private.json", {"answer": answer, "metadata": meta})
        if meta["action"] != "answer":
            raise UserError("补充后仍未给出建议，记录为待改进。")
        report["checks"].append("补充信息后给出建议")
        if any(entry["id"] in answer for entry in data["experiences"]):
            report["checks"].append("回答引用实际提供的经验编号")
        report["success"] = True
    except UserError as exc:
        report["success"] = False
        report["error"] = str(exc)
    finally:
        report["usage"] = client.usage
        report["attempts"] = budget["attempts"]
        atomic_json(args.output / "report.json", report)
    # 只输出验证结果与用量，不输出资料内容和密钥。
    print(__import__("json").dumps(report, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except UserError as exc:
        print(str(exc))
        raise SystemExit(1)

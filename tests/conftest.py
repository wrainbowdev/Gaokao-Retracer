import copy
import os
import uuid
from pathlib import Path

import pytest

from distillr.library import add_contributor, new_library, now

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_configure(config):
    if config.option.basetemp is None:
        # 不使用受限的系统临时目录；每次创建全新项目内目录，不删除历史运行。
        root = Path(__file__).resolve().parents[1] / ".codex-work" / "tests"
        root.mkdir(parents=True, exist_ok=True)
        target = root / uuid.uuid4().hex
        assert not target.exists() and target.resolve().parent == root.resolve()
        config.option.basetemp = str(target)


@pytest.fixture
def library():
    """所有条目为合成测试数据，不是真实贡献者经验。"""
    data = new_library("合成测试库")
    person = add_contributor(data, "测试同学甲", 2025, ["物理", "化学", "生物"])
    data["experiences"] = [{
        "id": "experience-001", "revision": 1, "contributor_id": person["id"],
        "topic": "study-method", "subjects": ["数学"], "title": "合成：分析数学失分",
        "problem": "数学考试丢分", "context": {"stage": "高三", "baseline": "90/150",
                                                   "goal": "稳住基础", "constraints": []},
        "steps": ["将失分分成概念、计算和时间分配，选择一类调整"],
        "rationale": None, "observed_outcome": None, "limitations": ["仅为测试数据"],
        "evidence": [{"source_id": "source-001", "source_type": "interview",
                      "basis": "first-person", "summary": "合成的来源摘要，不是真实证据。"}],
        "open_questions": [], "relations": [], "review": {"status": "reviewed", "reviewed_at": now()},
    }]
    return data


@pytest.fixture
def extraction_response():
    return {"summary": "合成测试：整理了一条时间管理经验。", "questions": ["尝试后的效果是什么？"],
            "experiences": [{"topic": "time-management", "subjects": [], "title": "合成：记录作业耗时",
                "problem": "作业太多安排不过来", "context": {"stage": "高三", "baseline": None,
                                                                "goal": "安排作业", "constraints": []},
                "steps": ["记录作业耗时"], "rationale": None, "observed_outcome": None,
                "limitations": [], "basis": "first-person", "evidence_summary": "合成的访谈证据概述。",
                "open_questions": []}]}


class FakeClient:
    """离线工作流单元测试替身；不验证真实模型行为。"""
    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete_json(self, system, user, **kwargs):
        self.calls.append((system, user, kwargs))
        return copy.deepcopy(self.response)

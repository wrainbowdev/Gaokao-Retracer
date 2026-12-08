"""六个明确主题的最低问答协议模拟；合成响应不代表真实模型质量。"""
import json

import pytest

from distillr.library import TOPICS
from distillr.workflows import BOUNDARY, consult
from scripts.offline_gateway import model_reply


@pytest.mark.parametrize("topic, question", [
    ("study-method", "高三数学90/150，计算失分多，先按已知信息给学习方法。"),
    ("study-planning", "高三怎样做学习规划，每天可用半小时，先按已知信息给建议。"),
    ("time-management", "高三作业太多，怎样做时间安排，先按已知信息给建议。"),
    ("mindset", "高三学习压力大，想调整心态，先按已知信息给建议。"),
    ("subject-selection", "高一选科在考虑兴趣和投入，先按已知信息给建议。"),
    ("college-application", "高考志愿如何比较院校和专业？"),
])
def test_all_declared_domains_have_minimal_cited_response(library, topic, question):
    record = library["experiences"][0]
    record["topic"] = topic
    record["title"] = "合成：" + TOPICS[topic]
    record["problem"] = question
    class SimulatedClient:
        def complete_json(self, system, user, **kwargs):
            assert "作业太多" in system and "心态" in system
            return model_reply(system, json.loads(user), 0)
    answer, metadata = consult(SimulatedClient(), [library], [], question)
    assert metadata["action"] == "answer"
    assert library["library_id"] + "/" + record["id"] in answer
    if topic == "time-management":
        assert "时间" in answer and "心态" in answer
    if topic == "college-application":
        assert BOUNDARY in answer

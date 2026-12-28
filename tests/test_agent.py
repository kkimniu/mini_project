"""Claude 응답을 흉내 내 tool-use 반복이 맞게 도는지 확인합니다 (실제 API 호출 없음)."""

import json
from types import SimpleNamespace as NS

import pytest

from api.agent import AgentError, run_agent


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.messages = NS(create=self._create)

    def _create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})  # 그때 상태를 복사
        return self.responses.pop(0)


def tool_use(id, name, input):
    return NS(type="tool_use", id=id, name=name, input=input)


def final(data):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=json.dumps(data, ensure_ascii=False))])


def test_loop_runs_tools_then_returns_json():
    client = FakeClient([
        NS(stop_reason="tool_use", content=[
            tool_use("t1", "get_pet_profile", {}),
            tool_use("t2", "search_vet_docs", {"query": "노란 토"}),
        ]),
        final({"level": "주의", "answer": "답", "reasons": ["이유"], "used_doc_ids": [7]}),
    ])
    tools = {
        "get_pet_profile": lambda i: {"profile": {"name": "콩이"}, "recent_records": []},
        "search_vet_docs": lambda i: {"found": True, "docs": [{"doc_id": 7, "title": "노란 토"}]},
    }
    r = run_agent(client, "claude-haiku-5-5", "노란 토를 해요", tools)
    assert r.level == "주의" and r.used_doc_ids == [7] and 7 in r.retrieved_docs

    second = client.requests[1]
    results = second["messages"][-1]["content"]
    assert [x["tool_use_id"] for x in results] == ["t1", "t2"]  # 한 메시지에 모아 보냄
    assert second["model"] == "claude-haiku-5-5"
    assert second["thinking"] == {"type": "adaptive"}


def test_tool_error_is_reported_not_raised():
    client = FakeClient([
        NS(stop_reason="tool_use", content=[tool_use("t1", "search_vet_docs", {"query": "x"})]),
        final({"level": "관찰", "answer": "답", "reasons": [], "used_doc_ids": []}),
    ])

    def broken(_):
        raise RuntimeError("DB 연결 끊김")

    run_agent(client, "m", "x", {"search_vet_docs": broken})
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "DB 연결 끊김" in result["content"]


def test_refusal_raises():
    client = FakeClient([NS(stop_reason="refusal", content=[])])
    with pytest.raises(AgentError):
        run_agent(client, "m", "x", {})


GOOD = {"level": "관찰", "answer": "지켜봐 주세요.", "reasons": ["한 번뿐"], "used_doc_ids": [1, 1],
        "related": True, "question_only": False}


def test_same_doc_cited_once():
    out = run_agent(FakeClient([final(GOOD)]), "m", "x", {})
    assert out.used_doc_ids == [1]


@pytest.mark.parametrize("bad", [
    {"level": "위험"}, {"level": None}, {"answer": ""}, {"reasons": "이유"},
    {"used_doc_ids": ["1"]}, {"related": "false"},
])
def test_wrong_output_values_are_agent_error(bad):
    with pytest.raises(AgentError):
        run_agent(FakeClient([final({**GOOD, **bad})]), "m", "x", {})

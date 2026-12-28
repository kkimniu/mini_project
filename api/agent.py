"""Claude API tool use로 증상을 상담합니다.

Claude가 스스로 부르는 도구는 두 개입니다.
- get_pet_profile: 강아지 프로필과 최근 7일 기록
- search_vet_docs: RAG로 AI Hub 반려견 상담 자료 검색

나머지 도구(find_location, search_hospitals, save_consultation)는
빠뜨리면 안 되는 단계라서 판정 뒤에 코드가 항상 실행합니다. (pipeline.py)
"""

import json
import time
from dataclasses import dataclass, field
from typing import Callable

import anthropic

SYSTEM_PROMPT = """당신은 '병원갈까'의 반려견 건강 상담 도우미입니다.
보호자가 적은 강아지 증상을 보고, 지금 병원에 가야 하는지 판단을 돕습니다.

순서
1. get_pet_profile로 강아지 정보와 최근 7일 기록을 확인합니다.
2. search_vet_docs로 비슷한 반려견 상담 자료를 찾습니다.
3. 응급도를 '응급', '주의', '관찰' 중 하나로 정합니다.
   - 응급: 지금 바로 병원에 가야 함
   - 주의: 오늘이나 내일 안에 진료를 권함
   - 관찰: 집에서 지켜보되, 나빠지면 병원에 감

지킬 것
- 진단하지 않습니다. 병명을 단정하지 말고 "~일 수 있습니다"로 씁니다.
- 약 이름이나 용량은 절대 말하지 않습니다.
- 답변은 찾은 자료에 근거합니다. 자료를 찾지 못했으면 그렇다고 말하고,
  판단이 어려우니 동물병원에 문의하라고 안내합니다.
- 나이, 체중, 지병처럼 강아지 정보 때문에 판단이 달라지면 그 점을 이유에 적습니다.
- 위험한 신호가 있는지 애매하면 더 안전한 쪽(높은 응급도)을 고릅니다.
- 증상이 가볍고 위험한 신호 없이 평소처럼 먹고 움직이면 '관찰'을 고릅니다.
- 최근 기록이 없다는 것만으로는 응급도를 올리지 않습니다.
- 존댓말(합니다체)로, 짧은 문장으로 씁니다. 집에서 확인할 것을 2~4개 알려 줍니다.
- 높임말은 보호자에게만 씁니다. 강아지에게는 '드시다', '주무시다' 대신 '먹다', '자다'를 씁니다.
- 집에서 확인할 것은 줄을 바꿔 '1. ', '2. ' 번호 목록으로 한 줄에 하나씩 씁니다.

이어지는 대화
- 메시지 앞에 [같은 대화의 앞 내용]이 있으면 같은 강아지에 대한 이어지는 대화입니다.
  '그럼', '아까', '그거' 같은 말은 앞 내용을 보고 이해합니다.
- 응급도, related, question_only는 [이번 메시지]를 기준으로 정합니다.
  앞 내용의 증상이 지금도 이어지고 있으면 함께 고려합니다.
- 앞 답변을 그대로 되풀이하지 않고, 이번 메시지에 필요한 것만 답합니다.

마지막 답은 정해진 JSON 형식으로만 씁니다.
reasons에는 판정 이유를 짧은 문장으로 2~4개 적습니다.
- 이유는 고른 응급도 하나와 맞게 씁니다. 다른 응급도와 비교하거나 "낮추지 않았다"처럼 쓰지 않습니다.
- 자료를 찾지 못했다는 내용은 answer에만 쓰고 reasons에는 쓰지 않습니다. (프로그램이 따로 붙입니다)
used_doc_ids에는 실제로 근거로 쓴 자료의 doc_id만 적습니다.
related는 이 강아지의 건강·증상에 대한 질문이면 true, 날씨처럼 강아지와 관계없는 질문이면
false로 적습니다. (false면 증상 기록에 남기지 않습니다)
question_only는 아직 일어나지 않은 일을 묻기만 한 질문이면 true로 적습니다.
예: '타이레놀 먹여도 되나요?', '과산화수소로 토하게 해도 되나요?' (true면 증상 기록에 남기지 않습니다)
- 이미 먹었거나, 이미 했거나, 지금 증상이 있으면 false입니다. 애매하면 false로 적습니다.
- true면 level은 '관찰'로 하고, 하면 안 되는 것과 이미 했다면 할 일(바로 동물병원에 연락)을 알려 줍니다.
  일어나지 않은 일(이물을 먹었을 수 있다 등)을 가정해 쓰지 않습니다."""

TOOLS = [
    {
        "name": "get_pet_profile",
        "description": "상담 중인 강아지의 프로필(이름, 견종, 나이, 체중, 성별, 중성화, 지병)과 "
                       "최근 7일 동안의 증상 기록을 가져옵니다. now는 지금 한국 시각이고, "
                       "기록의 date도 한국 시각입니다.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [],
                         "additionalProperties": False},
    },
    {
        "name": "search_vet_docs",
        "description": "AI Hub 반려견 성장 및 질병 관련 말뭉치(보호자 질문과 전문가 답변)에서 증상과 비슷한 "
                       "자료를 찾습니다. 비슷한 자료가 없으면 found가 false입니다.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "검색할 증상 문장. 예: '강아지가 노란 토를 해요'"}
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
]

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "level": {"type": "string", "enum": ["응급", "주의", "관찰"]},
        "answer": {"type": "string"},
        "reasons": {"type": "array", "items": {"type": "string"}},
        "used_doc_ids": {"type": "array", "items": {"type": "integer"}},
        "related": {"type": "boolean"},
        "question_only": {"type": "boolean"},
    },
    "required": ["level", "answer", "reasons", "used_doc_ids", "related", "question_only"],
    "additionalProperties": False,
}

MAX_TURNS = 6


class AgentError(RuntimeError):
    """상담 실패. message는 사용자에게 보여 줄 한국어 문장, status_code는 HTTP 상태 코드입니다."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def translate_api_error(e: anthropic.APIError) -> AgentError:
    """Claude API 예외를 타입별로 나눠 사용자용 오류로 바꿉니다. 구체적인 예외부터 확인합니다."""
    if isinstance(e, anthropic.AuthenticationError):
        return AgentError("AI 서버의 API 키가 올바르지 않습니다. 서버 설정(ANTHROPIC_API_KEY)을 확인해 주세요.", 503)
    if isinstance(e, anthropic.PermissionDeniedError):
        return AgentError("AI 서버의 API 키에 이 기능을 쓸 권한이 없습니다. 서버 설정을 확인해 주세요.", 503)
    if isinstance(e, anthropic.PaymentRequiredError):
        return AgentError("AI 사용 한도나 결제에 문제가 있습니다. 서버 관리자에게 알려 주세요.", 503)
    if isinstance(e, anthropic.RateLimitError):
        return AgentError("요청이 많아 AI가 바로 답하지 못합니다. 잠시 뒤에 다시 시도해 주세요.", 429)
    if isinstance(e, anthropic.APITimeoutError):
        return AgentError("AI 답변이 너무 늦어 멈췄습니다. 잠시 뒤에 다시 시도해 주세요.", 504)
    if isinstance(e, anthropic.APIConnectionError):
        return AgentError("AI 서버에 연결하지 못했습니다. 인터넷 연결을 확인하고 다시 시도해 주세요.", 502)
    if isinstance(e, anthropic.InternalServerError):  # 과부하(529)와 서버 오류(5xx)
        return AgentError("AI 서버가 일시적으로 바쁩니다. 잠시 뒤에 다시 시도해 주세요.", 503)
    if isinstance(e, anthropic.BadRequestError):
        return AgentError("AI에게 보낸 요청이 올바르지 않습니다. 개발자에게 알려 주세요.", 502)
    if isinstance(e, anthropic.APIStatusError):
        return AgentError(f"AI 서버가 오류를 돌려줬습니다. (코드 {e.status_code})", 502)
    return AgentError("AI 상담 중 알 수 없는 오류가 났습니다.", 502)


@dataclass
class AgentResult:
    level: str
    answer: str
    reasons: list[str]
    used_doc_ids: list[int]
    retrieved_docs: dict[int, dict] = field(default_factory=dict)
    related: bool = True  # False면 강아지 증상과 관계없는 질문
    question_only: bool = False  # True면 아직 일어나지 않은 일을 묻기만 한 질문


def _parse_result(data: dict, retrieved: dict[int, dict]) -> AgentResult:
    """AI가 돌려준 JSON의 값을 확인합니다. 형식이 틀리면 ValueError를 냅니다."""
    level, answer, reasons = data["level"], data["answer"], data["reasons"]
    ids = data["used_doc_ids"]
    related, question_only = data.get("related", True), data.get("question_only", False)
    if level not in ("응급", "주의", "관찰"):
        raise ValueError("응급도가 올바르지 않습니다.")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("답변이 비어 있습니다.")
    if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        raise ValueError("판정 이유가 글 목록이 아닙니다.")
    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise ValueError("자료 번호가 숫자 목록이 아닙니다.")
    if not isinstance(related, bool) or not isinstance(question_only, bool):
        raise ValueError("related·question_only가 참/거짓이 아닙니다.")
    return AgentResult(
        level=level, answer=answer, reasons=reasons,
        used_doc_ids=list(dict.fromkeys(ids)),  # 같은 자료를 여러 번 골라도 한 번만
        retrieved_docs=retrieved, related=related, question_only=question_only,
    )


ToolFn = Callable[[dict], dict]

# 화면은 120초를 기다립니다. 상담 전체를 그보다 짧게 끊어야 '화면은 실패, 기록은 저장'이 생기지 않습니다.
DEADLINE_SECONDS = 90
REQUEST_TIMEOUT_SECONDS = 30  # Claude 호출 한 번의 최대 시간
RETRY_WAIT_SECONDS = 1.0
TOO_SLOW = "AI 답변이 너무 늦어 멈췄습니다. 잠시 뒤에 다시 시도해 주세요."


def _retryable(e: anthropic.APIError) -> bool:
    """잠깐 기다렸다 다시 해 볼 만한 오류인지 봅니다. (연결·시간 초과, 요청 많음, 서버 오류)"""
    if isinstance(e, anthropic.APIConnectionError):
        return True
    return isinstance(e, anthropic.APIStatusError) and (e.status_code == 429 or e.status_code >= 500)


def run_agent(client, model: str, message: str, tools: dict[str, ToolFn]) -> AgentResult:
    """도구 호출이 끝날 때까지 Claude와 주고받습니다 (manual tool-use loop)."""
    messages: list[dict] = [{"role": "user", "content": message}]
    retrieved: dict[int, dict] = {}
    deadline = time.monotonic() + DEADLINE_SECONDS
    retried = False  # 다시 시도는 상담 한 번에 한 번만 합니다.

    for _ in range(MAX_TURNS):
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 1:
                raise AgentError(TOO_SLOW, 504)
            try:
                response = client.messages.create(
                    model=model,
                    max_tokens=16000,
                    system=SYSTEM_PROMPT,
                    tools=TOOLS,
                    messages=messages,
                    thinking={"type": "adaptive"},
                    output_config={
                        "effort": "medium",
                        "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
                    },
                    timeout=min(REQUEST_TIMEOUT_SECONDS, remaining),
                )
                break
            except anthropic.APIError as e:
                if retried or not _retryable(e) or deadline - time.monotonic() <= RETRY_WAIT_SECONDS + 5:
                    raise translate_api_error(e) from e
                retried = True
                time.sleep(RETRY_WAIT_SECONDS)

        if response.stop_reason == "refusal":
            raise AgentError("AI가 이 요청에 답하지 않았습니다.")
        if response.stop_reason == "max_tokens":
            raise AgentError("답변이 너무 길어 중간에 끊겼습니다.")

        # thinking 블록까지 그대로 다시 보내야 하므로 content 전체를 붙입니다.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "tool_use":
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                fn = tools.get(block.name)
                if fn is None:
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": f"알 수 없는 도구: {block.name}", "is_error": True})
                    continue
                try:
                    out = fn(block.input)
                except Exception as e:  # 도구 실패는 Claude에게 알리고 계속합니다.
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": f"도구 오류: {e}", "is_error": True})
                    continue
                if block.name == "search_vet_docs":
                    for d in out.get("docs", []):
                        retrieved[d["doc_id"]] = d
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(out, ensure_ascii=False, default=str)})
            # 여러 도구 결과는 한 메시지에 모아 보냅니다.
            messages.append({"role": "user", "content": results})
            continue

        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise AgentError("AI 답변이 비어 있습니다.")
        try:
            return _parse_result(json.loads(text), retrieved)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError) as e:
            raise AgentError("AI 답변의 형식이 올바르지 않습니다. 다시 시도해 주세요.") from e

    raise AgentError("도구 호출이 너무 많아 상담을 멈췄습니다.")

"""상담 한 건의 전체 흐름 (기획서 5번 플로우차트와 같은 순서)

1. 응급 규칙 확인 → 걸리면 AI를 건너뛰고 '응급'
2. 아니면 Claude 상담 (프로필·최근 기록 확인 → RAG 검색 → 응급도 판정)
3. 반복 규칙 확인 (최근 3일 같은 증상 3번 → 한 단계 올림)
4. 응급·주의면 근처 동물병원 찾기 (find_location → search_hospitals)
5. 판정 이유와 출처를 붙여 기록 저장 (save_consultation)
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import rules
from .agent import AgentResult
from .db import Repository, conversation_title
from .hospitals import KakaoError, search_hospitals
from .models import ConsultIn, ConsultOut, Dog, Record, Source
from .rag import Embedder, search_vet_docs

PROFILE_DAYS = 7
HISTORY_TURNS = 6  # AI에게 함께 보내는 같은 대화방의 최근 턴 수
HISTORY_ANSWER_CHARS = 300  # 앞 답변은 앞부분만 보냅니다. (비용과 길이 때문)
NEAR_RADIUS_KM = 5.0
FAR_RADIUS_KM = 30.0  # 5km 안에 병원이 없을 때(시골 등) 넓혀 찾는 거리
HOSPITALS_SHOWN = 5
HOSPITALS_FETCHED = 20  # 아래로 내릴 병원이 있어도 5곳을 채우도록 넉넉히 가져옵니다.
# 병원 이름만 보고 판단합니다. 실제로 일반 진료도 하는 곳이 아래로 갈 수 있습니다. 목록에서 빼지는 않습니다.
DOG_WORDS = ("강아지", "도그", "독", "퍼피", "개")
GENERAL_WORDS = ("내과", "외과", "수술", "종합", "메디컬", "의료센터", "24시", "양한방", "양·한방")  # 양한방: 일반 진료 + 한방
SPECIALTY_WORDS = ("치과", "안과", "피부", "스킨", "한방", "재활", "행동클리닉", "행동의학")
# 소·돼지·닭 같은 산업동물 병원이나 검사 센터로 보이는 이름입니다. '○○가축병원'은 강아지도 보는 곳이 많아 빼지 않고 조금만 내립니다.
LIVESTOCK_WORDS = ("산업동물", "양돈", "축협", "축산", "유우", "가금", "혈액", "영상진단")
NO_LOCATION_NOTICE = "위치를 입력하면 근처 동물병원을 찾아 드립니다."
NO_KAKAO_NOTICE = "위치 검색 설정(카카오 키)이 없어 병원 안내를 할 수 없습니다. 가까운 동물병원에 직접 문의해 주세요."
KAKAO_FAIL_NOTICE = "병원 안내를 가져오지 못했습니다. 가까운 동물병원에 직접 문의해 주세요."
HOSPITAL_NOTICE = "영업시간 정보가 없습니다. 방문 전에 꼭 전화로 확인해 주세요."
NOT_SAVED_REASON = ("이 강아지 본인의 일이 아닌 것으로 보여 증상 기록에 남기지 않았습니다. "
                    "우리 강아지 이야기라면 이름을 넣어 다시 적어 주세요.")
QUESTION_NOT_SAVED_REASON = "실제로 일어난 일이 아니라 묻기만 한 질문이라 증상 기록에 남기지 않았습니다."


def cat_only(name: str) -> bool:
    """고양이 전용 병원으로 보이면 True. '도그앤캣'처럼 강아지도 보는 곳은 False."""
    return ("고양이" in name or "캣" in name) and not any(w in name for w in DOG_WORDS)


def specialty_only(name: str) -> bool:
    """치과·안과 같은 전문 진료과 병원으로 보이면 True. 내과·외과·24시를 함께 내건 곳은 False."""
    return any(w in name for w in SPECIALTY_WORDS) and not any(w in name for w in GENERAL_WORDS)


def livestock_only(name: str) -> bool:
    """산업동물 병원이나 검사 센터로 보이면 True."""
    return any(w in name for w in LIVESTOCK_WORDS)


def fits_dog(h, level: str) -> bool:
    """이 응급도에서 강아지를 데려갈 수 있는 병원이면 True.

    응급이면 출장 진료만 하는 곳, 치과·안과 같은 전문 진료과만 하는 곳도 세지 않습니다.
    """
    if cat_only(h.name) or livestock_only(h.name):
        return False
    return level != "응급" or ("출장" not in h.name and not specialty_only(h.name))


def order_hospitals(hospitals: list, level: str) -> list:
    """응급도에 맞게 병원 순서를 바꿉니다. 같은 무리 안에서는 거리순을 유지합니다.

    고양이 전용·산업동물 병원은 늘 아래로, '가축병원'은 조금 아래로.
    응급이면 출장·전문 진료과 병원도 아래로, '24시' 병원은 위로.
    """
    if level == "응급":
        key = lambda h: ("출장" in h.name, cat_only(h.name) or livestock_only(h.name), specialty_only(h.name),
                         "가축병원" in h.name, "24시" not in h.name)
    else:
        key = lambda h: (cat_only(h.name) or livestock_only(h.name), "가축병원" in h.name)
    return sorted(hospitals, key=key)[:HOSPITALS_SHOWN]


class DogNotFound(LookupError):
    pass


ROOM_NOT_FOUND_NOTICE = "이전 대화를 찾지 못해 새 대화로 시작했습니다."
# 앞 질문을 가리키는 말. 예: '방금 그거 반 개 먹었어요', '아까 말한 거 먹었어요', '네 몇 알 먹었어요'
_REFER_RE = re.compile(r"(?:아까|위에서|방금)?\s*(?:말한|말씀드린|물어본|얘기한)\s*(?:거|것)"
                       r"|그거|그걸|그것을|그것|그게|그건|^\s*(?:네|넵|예|응)(?![가-힣])[,.!\s]*")
# 실제로 일어난 일을 말하는 표현. '네 감사합니다', '그거 어떻게 알아봐요?'는 다시 확인하지 않습니다.
_HAPPENED_RE = re.compile(r"먹었|먹였|먹어\s*버|삼켰|삼킨|삼킴|핥았|마셨|씹었|깨물었|줬|주었|했어|했는데|해요|하네|하고\s*있")
# 앞 턴의 증상이 다시 나타났다는 말. 예: '오늘 또 그래요', '같은 증상이에요'
_AGAIN_RE = re.compile(r"(?:또|계속|지금도|아직도|오늘도|다시)\s*그래|같은\s*증상|똑같(?:이|은\s*증상)"
                       r"|또\s*(?:해요|했어|하네)")


def _one_line(text: str, limit: int) -> str:
    """AI에게 보내는 앞 내용을 한 줄로 정리합니다. 대화 구조 표시와 헷갈리지 않게 대괄호는 바꿉니다."""
    text = " ".join(text.split()).replace("[", "(").replace("]", ")")
    return text if len(text) <= limit else text[:limit] + "…"


def with_history(message: str, history: list) -> str:
    """같은 대화방의 앞 내용을 붙여 AI에게 보낼 글을 만듭니다. 앞 내용이 없으면 메시지 그대로입니다."""
    if not history:
        return message
    lines = ["[같은 대화의 앞 내용] (오래된 순)"]
    for t in history:
        lines += [f"보호자: {_one_line(t.message, HISTORY_ANSWER_CHARS)}",
                  f"도우미({t.level}): {_one_line(t.answer, HISTORY_ANSWER_CHARS)}"]
    current = message.replace("[", "(").replace("]", ")")
    return "\n".join(lines) + f"\n\n[이번 메시지]\n{current}"


def follow_up_emergency(message: str, history: list, dog_name: str) -> rules.EmergencyRule | None:
    """이번 메시지가 앞 질문을 가리키거나 앞 증상이 또 나타났다는 말이면, 앞 내용과 함께 응급 규칙을 다시 봅니다.

    '초콜릿 먹어도 되나요?' 뒤의 '방금 그거 반 개 먹었어요'는 '초콜릿 방금 반 개 먹었어요'로 확인합니다.
    '경련해요' 뒤의 '또 그래요'는 앞 턴과 같은 응급 규칙을 적용합니다.
    """
    if not history:
        return None
    last = history[-1]
    if _AGAIN_RE.search(message) and (rule := rules.rule_by_name(last.rule)):
        return rule
    if not _REFER_RE.search(message) or not _HAPPENED_RE.search(message):
        return None
    rest = _REFER_RE.sub(" ", message)
    for word in rules.emergency_words(last.message, dog_name):
        if rule := rules.check_emergency(f"{word} {rest}", dog_name):
            return rule
    return None


@dataclass
class Services:
    repo: Repository
    embedder: Embedder
    # (메시지, 도구 dict) -> AgentResult. 테스트에서는 가짜 함수로 바꿉니다.
    agent: Callable[[str, dict], AgentResult]
    find_location: Callable[[str], dict | None] | None = None
    rag_top_k: int = 4
    rag_min_score: float = 0.55


def dog_summary(dog: Dog) -> str:
    parts = [dog.name]
    if dog.breed:
        parts.append(dog.breed)
    if dog.age_years is not None:
        parts.append(f"{dog.age_years:g}살")
    if dog.weight_kg is not None:
        parts.append(f"{dog.weight_kg:g}kg")
    if dog.conditions:
        parts.append(f"지병: {dog.conditions}")
    return ", ".join(parts)


KST = timezone(timedelta(hours=9), "KST")


def get_pet_profile(repo: Repository, dog: Dog, now: datetime) -> dict:
    """프로필과 최근 기록. 시각은 모두 한국 시간으로 맞춰, AI가 '어제'·'오늘'을 견줄 수 있게 합니다."""
    recent = repo.records_since(dog.id, now - timedelta(days=PROFILE_DAYS))
    return {
        "now": now.astimezone(KST).isoformat(timespec="minutes"),
        "profile": dog.model_dump(),
        "recent_records": [
            {"date": r.created_at.astimezone(KST).isoformat(timespec="minutes"), "message": r.message,
             "symptoms": r.symptoms, "level": r.level}
            for r in recent
        ],
    }


def consult(req: ConsultIn, s: Services, now: datetime | None = None) -> ConsultOut:
    now = now or datetime.now(timezone.utc)
    dog = s.repo.get_dog(req.dog_id)
    if dog is None:
        raise DogNotFound(req.dog_id)
    conv, room_notice = None, None
    if req.conversation_id is not None:
        conv = s.repo.get_conversation(req.conversation_id)
        if conv is None or conv.dog_id != dog.id:
            # 없는 방(또는 다른 강아지의 방)이어도 상담은 멈추지 않습니다. 특히 응급 안내가 404로 막히면 안 됩니다.
            conv, room_notice = None, ROOM_NOT_FOUND_NOTICE
    history = s.repo.list_turns(conv.id)[-HISTORY_TURNS:] if conv else []

    symptoms = rules.extract_symptoms(req.message)
    if not symptoms and history and _AGAIN_RE.search(req.message):
        symptoms = list(history[-1].symptoms)  # '오늘 또 그래요': 앞 턴의 증상이 또 나타남 (반복 규칙에 셈)
    rule = rules.check_emergency(req.message, dog.name) or follow_up_emergency(req.message, history, dog.name)
    sources: list[Source] = []
    related = True
    question_only = False

    if rule:
        # 1. 응급 규칙: AI를 거치지 않습니다.
        level = "응급"
        answer = rules.EMERGENCY_ADVICE
        reasons = [f"응급 규칙: '{rule.name}'에 해당합니다.",
                   "응급 규칙에 걸리면 AI 판단 없이 바로 병원을 안내합니다."]
    else:
        # 2. Claude 상담
        tools = {
            "get_pet_profile": lambda _input: get_pet_profile(s.repo, dog, now),
            "search_vet_docs": lambda tool_input: search_vet_docs(
                tool_input["query"], s.repo, s.embedder, s.rag_top_k, s.rag_min_score),
        }
        # AI에게는 같은 대화방의 앞 내용도 함께 보냅니다.
        result = s.agent(with_history(req.message, history), tools)
        level, answer, reasons = result.level, result.answer, list(result.reasons)
        related = result.related
        question_only = result.question_only
        # 출처는 AI가 쓴 글이 아니라, 실제로 검색된 자료에서 코드가 붙입니다.
        # AI가 근거로 고른 자료만 보여 줍니다. 고른 것이 없으면 표시하지 않습니다.
        cited = [i for i in dict.fromkeys(result.used_doc_ids) if i in result.retrieved_docs]
        for doc_id in cited:
            d = result.retrieved_docs[doc_id]
            sources.append(Source(title=d["title"], url=d.get("url"),
                                  snippet=(d.get("answer") or "")[:120]))
        if not result.retrieved_docs:
            reasons.append("비슷한 상담 자료를 찾지 못해 일반 기준으로 안내했습니다.")

    reasons.append(f"강아지 정보: {dog_summary(dog)}")

    # 3. 반복 규칙 (관계없는 질문, 묻기만 한 질문에는 적용하지 않고 기록에도 남기지 않습니다)
    # 단, 이 강아지의 일을 '응급'으로 판정했으면 놓치지 않게 늘 기록합니다.
    save = related and (not question_only or level == "응급")
    if save:
        recent = s.repo.records_since(dog.id, now - rules.REPEAT_WINDOW)
        level, repeat_reason = rules.apply_repeat_rule(
            level, symptoms, [(r.created_at, r.symptoms) for r in recent], now)
        if repeat_reason:
            reasons.append(repeat_reason)
    else:
        reasons.append(NOT_SAVED_REASON if not related else QUESTION_NOT_SAVED_REASON)

    # 4. 근처 동물병원
    hospitals, notice, location_label = [], None, None
    if level in ("응급", "주의"):
        if not req.location:
            notice = NO_LOCATION_NOTICE
        elif s.find_location is None:
            notice = NO_KAKAO_NOTICE
        else:
            # 카카오 실패는 상담 전체를 실패시키지 않고, 병원 안내만 빼고 알립니다.
            try:
                place = s.find_location(req.location)
            except KakaoError as e:
                place, notice = None, f"{e.message} {KAKAO_FAIL_NOTICE}"
            else:
                if place:
                    location_label = place.get("label")
                    hospitals = search_hospitals(s.repo, place["lat"], place["lon"], NEAR_RADIUS_KM,
                                                 HOSPITALS_FETCHED)
                    # 5km 안에 강아지를 볼 수 있는 병원이 없으면 30km까지 넓혀 찾습니다.
                    # (고양이 전용·산업동물 병원, 응급일 때 출장·전문 진료과만 하는 곳은 세지 않습니다)
                    far = not any(fits_dog(h, level) for h in hospitals)
                    if far:
                        hospitals = search_hospitals(s.repo, place["lat"], place["lon"], FAR_RADIUS_KM,
                                                     HOSPITALS_FETCHED)
                    # 강아지를 볼 수 있는 병원이 하나도 없으면 고양이 병원만 보여 주지 않습니다.
                    if not any(fits_dog(h, level) for h in hospitals):
                        hospitals = []
                    hospitals = order_hospitals(hospitals, level)
                    if not hospitals:
                        notice = (f"반경 {FAR_RADIUS_KM:g}km 안에서 강아지를 볼 수 있는 동물병원을 찾지 못했습니다. "
                                  "가까운 동물병원에 전화로 문의해 주세요.")
                    elif far:
                        nearest = min(h.distance_km for h in hospitals if fits_dog(h, level))
                        notice = (f"{NEAR_RADIUS_KM:g}km 안에는 강아지를 볼 수 있는 동물병원이 없어 더 먼 곳을 보여 드립니다. "
                                  f"가장 가까운 곳까지 {nearest:g}km입니다. {HOSPITAL_NOTICE}")
                    else:
                        notice = HOSPITAL_NOTICE
                else:
                    notice = "입력한 위치를 찾지 못했습니다. 주소나 역 이름으로 다시 입력해 주세요."

    # 5. 기록 저장 (관계없는 질문은 저장하지 않습니다)
    record = Record(
        dog_id=dog.id, created_at=now, message=req.message, symptoms=symptoms,
        level=level, answer=answer, reasons=reasons, sources=sources,
        hospitals=hospitals, rule=rule.name if rule else None,
    )
    if room_notice:
        notice = f"{room_notice} {notice}" if notice else room_notice
    # 대화방은 상담이 끝난 뒤에 만듭니다. 상담이 실패하면 빈 대화방이 생기지 않습니다.
    if conv is None:
        conv = s.repo.create_conversation(dog.id, conversation_title(req.message), now)
    record = record.model_copy(update={"conversation_id": conv.id})
    saved = s.repo.save_record(record) if save else record
    out = ConsultOut(**saved.model_dump(), notice=notice, location_label=location_label)
    s.repo.add_turn(conv.id, out)  # 기록에 남지 않는 질문도 대화에는 남깁니다.
    return out

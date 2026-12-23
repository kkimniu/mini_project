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
NO_DOCS_REASON = "비슷한 상담 자료를 찾지 못해 일반 기준으로 안내했습니다."
NOT_CITED_REASON = "찾은 상담 자료가 이 질문과 잘 맞지 않아 일반 기준으로 안내했습니다."
# 앞 질문을 가리키는 말 바로 뒤에 먹었다는 말이 붙을 때만 봅니다.
# 예: '방금 그거 반 개 먹었어요', '그거 방금 먹었어요', '네 몇 알 먹었어요', '그거 먹고 토했어요'
# 가리키는 말 없이 먹었다는 말로 시작해도 봅니다. 예: '먹었어요', '이미 먹었는데요'
# '네 알려주셔서 감사해요', '네 사과 줬어요', '네 밥은 먹었어요'는 해당하지 않습니다.
# 응급을 놓치지 않는 쪽으로 넓게 잡습니다. (먹은 게 아닌데 응급이 나오면 병원에 한 번 더 가는 것으로 끝나지만,
# 먹은 것을 놓치면 위험합니다)
_QTY = r"(?:(?:[0-9]+|한|두|세|네|반|몇|하나|둘|셋|여러)\s*(?:알|개비|개|모금|조각|입|잔|봉지|통|캔|숟가락)?)"
_ADV = r"(?:(?:벌써|이미|좀|조금|많이|다|방금|아까|몰래|결국|혼자|실수로|아마|전부|거의)\s*){0,3}"
_ATE = (r"(먹었|먹였|먹어\s*버렸|먹고|먹어서|먹은\s*뒤|먹은\s*(?:것|거)\s*같|삼켰|삼킨|핥았|핥아\s*먹"
        r"|마셨|씹었|주워\s*먹)")
_REFER_ATE_RE = re.compile(
    r"(?:(?:(?:아까|위에서|방금)?\s*(?:말한|말씀드린|물어본|얘기한)\s*(?:거|것)|그거|그걸|그것을|그것|그게"
    r"|^\s*(?:네|넵|예|응)(?![가-힣])[,.!\s]*)"
    r"\s*(?:을|를|이|가|도)?\s*" + _ADV + _QTY + r"?\s*(?:을|를|이나|정도|쯤)?\s*"
    r"|^\s*" + _ADV + _QTY + r"?\s*(?:을|를|이나|정도|쯤)?\s*)" + _ADV + _ATE)
# 답의 첫머리 주어는 떼고 봅니다. 예: '콩이가 먹었어요', '우리 애가 한 조각 먹었어요'
_SUBJECT_RE = r"^\s*(?:우리\s*)?(?:{name}|애|아이|강아지|얘|걔)(?:가|이|는|도)?\s+"
# 먹었다는 말 뒤에 이런 말이 오면 먹지 않은 것입니다. 예: '먹었냐고요? 아니요', '삼켰을까 봐 걱정했는데 아니었어요'
# 앞에 오는 '아니요'('아니요, 이미 먹었어요')는 보지 않습니다.
_ATE_DENIED_AFTER_RE = re.compile(r"아니요|아뇨|아니에요|아니었|안\s*먹었|안\s*먹였|않았|까\s*봐|는지는?\s*모르")
# 대화를 마무리하는 말. 이 턴을 지나서는 더 앞의 음식을 찾지 않습니다.
_CLOSING_RE = re.compile(r"감사|고맙|고마워|알겠|알았어")
# '그거 먹고 싶어해요', '그거 먹고 나면 어떻게 돼요?', '그거 먹어서 생기는 증상이 뭐예요?'는 묻는 말입니다.
_ATE_THEN = ("먹고", "먹어서", "먹은 뒤", "먹은뒤")
_ASK_AFTER_RE = re.compile(r"^\s*(?:싶|나면|난\s*다음|난\s*뒤)")
_QUESTION_END_RE = re.compile(r"(?:[?？]|뭐예요|뭔가요|어떻게\s*돼요|되나요|될까요|어때요)\s*$")
# 앞 턴의 증상이 다시 나타났다는 말. 예: '오늘 또 그래요', '또 그러네요', '다시 시작했어요', '같은 증상이에요'
_AGAIN_RE = re.compile(r"(?:또|계속|지금도|아직도|오늘도|다시)\s*(?:그래|그러네|그러고|그랬|시작)"
                       r"|같은\s*증상|똑같(?:이|은\s*증상)|또\s*(?:해요|했어|하네)")
# '다시 그래도 괜찮을까요?', '또 그러면 어떡해요?', '같은 증상은 없어요', '또 그래요?'처럼
# 그 말 바로 뒤가 가정·부정·물음이면 다시 나타난 것으로 보지 않습니다.
# 뒤쪽의 '어떡해요?', '병원 가야 할까요?', '멈추지 않아요'는 보지 않습니다. (겁먹은 보호자의 말투일 수 있음)
_NOT_AGAIN_AFTER_RE = re.compile(r"[가-힣]{0,2}?(?:면|도|더라도)(?![가-힣])|[은는]?\s*(?:없|아니|않|안\s)"
                                 r"|요?\s*[?？]\s*$")
# 같은 방에서 증상을 새로 세는 말. 없고 몇 시간 안이면 같은 일을 이어 설명한 것으로 보고 반복 규칙에 다시 세지 않습니다.
# '오늘도·아침에도'는 바로 뒤(두 낱말 안)에 증상 말이 올 때만 봅니다. ('저녁도 잘 먹었어요'는 아님)
# '또한'의 '또'는 보지 않습니다.
_NEW_EVENT_RE = re.compile(r"또(?!한)|다시|재발|한\s*번\s*더"
                           r"|(?:오늘|아침|점심|저녁|밤|새벽)(?:에)?도\s*(?:[가-힣]+\s+){0,2}?"
                           r"(?:토|구토|설사|기침|경련|발작|그래|그랬|그러|쌌|싸|게워|헐떡|긁|핥|절)")
SAME_EVENT_WINDOW = timedelta(hours=6)
AGAIN_WINDOW = timedelta(days=3)
REFER_LOOKBACK_TURNS = 3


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


def again_source(message: str, history: list, now: datetime):
    """'또 그래요'가 가리키는 앞 턴을 찾습니다. 없으면 None.

    최근 3일 안에서 증상이나 응급 규칙이 있는 가장 최근 턴입니다. '괜찮아졌어요'처럼 증상이 없는 턴은 건너뜁니다.
    부정·질문('같은 증상은 없어요', '다시 그래도 괜찮을까요?')이면 찾지 않습니다.
    """
    m = _AGAIN_RE.search(message)
    if not m or _NOT_AGAIN_AFTER_RE.match(message[m.end():]):
        return None
    for t in reversed(history):
        if now - t.created_at > AGAIN_WINDOW:
            return None
        if t.symptoms or t.rule:
            return t
    return None


def _denied_in(text: str, word: str) -> bool:
    """앞 질문에서 그 단어를 부정했으면 True. 예: '초콜릿은 안 먹었어요'"""
    norm = re.sub(r"[\s\.,!?~·]+", "", text)
    return bool(re.search(re.escape(word) + r"(?:은|는|을|를|이|가|도)?(?:안|못|먹지않|먹은적없|없)", norm))


def follow_up_emergency(message: str, history: list, dog_name: str, now: datetime) -> rules.EmergencyRule | None:
    """이번 메시지가 앞 질문을 가리키거나 앞 증상이 또 나타났다는 말이면, 앞 내용과 함께 응급 규칙을 다시 봅니다.

    - '초콜릿 먹어도 되나요?' 뒤의 '방금 그거 반 개 먹었어요' → 초콜릿 섭취 (먹는 규칙만, 앞에서 부정한 단어는 제외)
    - '경련해요 → 괜찮아졌어요' 뒤의 '또 그래요' → 경련·발작 (증상 규칙만. 먹은 일은 '또 그래요'로 새로 생기지 않음)
    """
    if not history:
        return None
    source = again_source(message, history, now)
    if source and (rule := rules.rule_by_name(source.rule)):
        if rule.name not in rules.INGESTION_RULES:
            return rule
        # '초콜릿 먹고 경련해요'처럼 먹은 일과 함께 말한 경련 같은 응급 증상이 또 나타났는지 봅니다.
        if other := rules.check_emergency(source.message, dog_name, skip_rules=rules.INGESTION_RULES):
            return other
    if not refers_to_eating(message, dog_name):
        return None
    # 최근 몇 턴(3일 안)에서 먹은 것을 찾습니다. 중간에 '몇 개까지 괜찮아요?' 같은 질문이 끼어도 됩니다.
    # 하지만 중간 턴이 다른 증상 이야기이거나('사료를 바꿨는데 설사해요') 대화를 마무리한 말이면('감사합니다')
    # 그보다 앞은 다른 이야기로 보고 찾지 않습니다.
    for i, t in enumerate(list(reversed(history))[:REFER_LOOKBACK_TURNS]):
        if now - t.created_at > AGAIN_WINDOW:
            break
        for rule, word in rules.emergency_words(t.message, dog_name):
            if rule.name in rules.INGESTION_RULES and not _denied_in(t.message, word):
                return rule
        if t.symptoms or _CLOSING_RE.search(t.message):
            break
    return None


def refers_to_eating(message: str, dog_name: str = "") -> bool:
    """'그거 먹었어요'처럼 앞에서 말한 것을 먹었다는 말이면 True.

    '그거 먹고 싶어해요' 같은 물음, '먹었냐고요? 아니요' 같은 부정은 False.
    """
    name = re.escape(dog_name.strip()) if dog_name.strip() else "(?!)"
    # 공백을 먼저 한 칸으로 줄입니다. 공백이 길게 이어지면 아래 정규식이 아주 오래 걸립니다. ('네' + 공백 200칸 → 4분 넘게)
    message = " ".join(message.split())
    message = re.sub(_SUBJECT_RE.format(name=name), "", message, count=1)
    m = _REFER_ATE_RE.search(message)
    if not m or _ATE_DENIED_AFTER_RE.search(message[m.end():]):
        return False
    if m.group(1).replace(" ", "") in {x.replace(" ", "") for x in _ATE_THEN}:
        if _ASK_AFTER_RE.match(message[m.end():]) or _QUESTION_END_RE.search(message):
            return False
    return True


def repeat_events(recent: list, conversation_id: int | None) -> list[tuple[datetime, list[str]]]:
    """반복 규칙에 셀 (시각, 증상) 목록. 같은 방에서 몇 시간 안에 같은 증상을 이어 설명한 것은 한 번만 셉니다.

    '또·다시·오늘도'가 들어간 기록이나, 같은 방이라도 몇 시간이 지난 기록은 새로 일어난 일로 보고 셉니다.
    """
    last_seen: dict[tuple[int, str], datetime] = {}
    events = []
    for r in recent:
        new = list(r.symptoms)
        if r.conversation_id is not None and not _NEW_EVENT_RE.search(r.message):
            new = [x for x in r.symptoms if not _said_recently(last_seen, r.conversation_id, x, r.created_at)]
        if r.conversation_id is not None:
            for x in r.symptoms:
                last_seen[(r.conversation_id, x)] = r.created_at
        events.append((r.created_at, new))
    return events


def _said_recently(last_seen: dict, conversation_id: int, symptom: str, at: datetime) -> bool:
    t = last_seen.get((conversation_id, symptom))
    return t is not None and at - t <= SAME_EVENT_WINDOW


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
    if not symptoms and (source := again_source(req.message, history, now)):
        symptoms = list(source.symptoms)  # '오늘 또 그래요': 앞 턴의 증상이 또 나타남 (반복 규칙에 셈)
    rule = (rules.check_emergency(req.message, dog.name)
            or follow_up_emergency(req.message, history, dog.name, now))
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
            reasons.append(NO_DOCS_REASON)
        elif not cited:
            reasons.append(NOT_CITED_REASON)

    reasons.append(f"강아지 정보: {dog_summary(dog)}")

    # 3. 반복 규칙 (관계없는 질문, 묻기만 한 질문에는 적용하지 않고 기록에도 남기지 않습니다)
    # 단, 이 강아지의 일을 '응급'으로 판정했으면 놓치지 않게 늘 기록합니다.
    save = related and (not question_only or level == "응급")
    if save:
        recent = s.repo.records_since(dog.id, now - rules.REPEAT_WINDOW)
        # 같은 방에서 몇 시간 안에 이미 말한 증상을 이어 설명하면('토한 건 노란색 물 같았어요') 새로 세지 않습니다.
        counting = symptoms
        if conv and not _NEW_EVENT_RE.search(req.message):
            said = {x for r in recent if r.conversation_id == conv.id and now - r.created_at <= SAME_EVENT_WINDOW
                    for x in r.symptoms}
            counting = [x for x in symptoms if x not in said]
        level, repeat_reason = rules.apply_repeat_rule(level, counting, repeat_events(recent, conv.id if conv else None), now)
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
    # 대화방·기록·대화 저장은 한 번에 합니다. 중간에 DB 오류가 나면 아무것도 남지 않습니다.
    # (기록만 남으면 보호자는 오류를 받았는데 반복 규칙에는 세어집니다)
    with s.repo.atomic():
        if conv is None:
            conv = s.repo.create_conversation(dog.id, conversation_title(req.message), now)
        record = record.model_copy(update={"conversation_id": conv.id})
        saved = s.repo.save_record(record) if save else record
        out = ConsultOut(**saved.model_dump(), notice=notice, location_label=location_label)
        s.repo.add_turn(conv.id, out)  # 기록에 남지 않는 질문도 대화에는 남깁니다.
    return out

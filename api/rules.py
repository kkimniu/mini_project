"""AI가 아닌 규칙으로 처리하는 부분입니다.

1. 응급 규칙: 응급 키워드가 있으면 AI를 거치지 않고 바로 '응급'으로 판정합니다.
2. 증상 추출: 글에서 증상을 뽑아 기록에 남깁니다.
3. 반복 규칙: 최근 3일 동안 같은 증상이 3번 이상이면 응급도를 한 단계 올립니다.

키워드 목록은 초안입니다. KISTI 동물질병 증상분류 데이터로 다듬어야 하며,
수의사 검수를 받지 않았습니다. (api/data/emergency_rules_sources.md 참고)
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

LEVELS = ["관찰", "주의", "응급"]

REPEAT_WINDOW = timedelta(days=3)
REPEAT_THRESHOLD = 3

EMERGENCY_ADVICE = (
    "응급일 수 있습니다. 지금 바로 동물병원에 전화하고 방문해 주세요.\n"
    "밤이나 휴일이면 24시 동물병원에 먼저 전화해 주세요.\n"
    "무엇을, 얼마나, 언제 먹었는지(또는 증상이 언제 시작됐는지) 메모해 가면 진료에 도움이 됩니다.\n"
    "병원 안내 없이 집에서 억지로 토하게 하거나 약을 먹이지 마세요."
)


@dataclass(frozen=True)
class EmergencyRule:
    name: str
    keywords: tuple[str, ...]


EMERGENCY_RULES: tuple[EmergencyRule, ...] = (
    EmergencyRule("초콜릿 섭취", ("초콜릿", "초콜렛", "초코렛", "초코파이", "초코과자", "초코쿠키", "초코바", "코코아")),
    EmergencyRule("포도·건포도 섭취", ("포도", "건포도")),
    EmergencyRule("자일리톨 섭취", ("자일리톨", "무설탕껌")),
    EmergencyRule("양파·마늘 섭취", ("양파", "마늘")),
    EmergencyRule("마카다미아 섭취", ("마카다미아", "마카다미")),
    EmergencyRule("술·알코올 섭취", ("알코올", "술을마", "술을핥", "맥주를마", "소주를마", "와인을마")),
    EmergencyRule("사람 약 섭취", ("사람약", "알약을먹", "알약을삼", "진통제를먹", "감기약을먹", "약을잘못먹")),
    EmergencyRule("쥐약·살충제·부동액 섭취", ("쥐약", "살충제", "농약", "부동액")),
    EmergencyRule("세제·락스 섭취", ("락스", "표백제", "세제를먹", "세제를마", "세제를핥")),
    EmergencyRule("경련·발작", ("경련", "발작")),
    EmergencyRule("호흡 곤란", ("숨을못", "숨쉬기힘", "호흡곤란", "숨을안쉬", "숨이안쉬", "혀가파랗", "잇몸이파랗", "잇몸이하얗")),
    EmergencyRule("의식 저하", ("의식이없", "의식을잃", "쓰러졌", "일어나지못", "기절")),
    EmergencyRule("피를 토하거나 많은 혈변", ("피를토", "토에피", "피가섞인토", "혈변", "피똥")),
    EmergencyRule("출혈이 멈추지 않음", ("피가멈추지", "피가안멈", "출혈이멈추지", "출혈이안멈")),
    EmergencyRule("헛구역질과 배 부풂", ("배가부풀", "배가빵빵", "헛구역질만")),
    EmergencyRule("소변을 못 봄", ("소변을못", "오줌을못", "소변이안나")),
    EmergencyRule("사고·추락", ("교통사고", "차에치", "높은곳에서떨어", "계단에서떨어", "추락")),
    EmergencyRule("목막힘·질식", ("목에걸려", "목에걸렸", "질식")),
    EmergencyRule("감전·화상·물에 빠짐", ("감전", "전선을깨", "전선을씹", "화상을입", "물에빠져", "익사")),
    EmergencyRule("벌·뱀에 물림", ("벌에쏘", "뱀에물", "뱀이물")),
    EmergencyRule("열사병 의심", ("열사병",)),
)

# 키워드가 들어 있어도 위험과 상관없는 말입니다. 검사 전에 지웁니다.
EMERGENCY_IGNORE: tuple[str, ...] = ("처방약", "처방받은약", "포도당", "청포도맛", "포도맛")

# 구토의 '토'는 한 글자라 글자 포함 검사로는 '토마토', '토요일'도 잡습니다.
# 그래서 '토' 앞이 한글이 아니거나 조사일 때만 구토로 봅니다.
_VOMIT_RE = re.compile(r"(?:(?<![가-힣])|(?<=[을를이가은는도만]))토\s*(?:했|해|를|가|함|하|한|할)")

SYMPTOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "구토": ("구토", "토사물", "노란토", "누런토", "하얀토", "흰토", "거품토", "갈색토", "초록토", "게워", "게우"),
    "설사": ("설사", "묽은변", "묽은똥", "물똥", "무른변", "무른똥"),
    "혈변": ("혈변", "피똥", "변에피", "변에서피", "피가섞인변", "피섞인변"),
    "식욕 부진": ("밥을안", "밥을못", "식욕이없", "식욕이떨어", "식욕이줄", "식욕부진", "식욕저하",
              "입맛이없", "안먹어", "안먹고", "안먹네", "사료를안", "간식도안"),
    "기침": ("기침", "켁켁", "캑캑"),
    "무기력": ("기운이없", "기력이없", "힘이없", "무기력", "축처", "늘어져", "처져"),
    "다리 절음": ("절뚝", "다리를절", "절어"),
    "가려움": ("가려", "긁고", "계속긁", "몸을긁", "귀를긁", "발을핥", "발을계속핥", "계속핥"),
    "이물 섭취": ("삼켰", "주워먹", "먹어버렸", "뜯어먹"),
    "경련": ("경련", "발작"),
    "호흡 이상": ("숨을못", "호흡이", "숨이", "헐떡", "숨소리"),
    "배뇨 이상": ("소변을자주", "오줌을자주", "소변이안", "소변을못", "오줌을못", "소변에피",
              "혈뇨", "소변이붉", "찔끔", "소변을많이", "오줌을많이", "소변실수", "오줌실수"),
}


def _normalize(text: str) -> str:
    """띄어쓰기와 문장부호를 지워 '초콜릿 을 먹었' 같은 변형도 찾게 합니다."""
    return re.sub(r"[\s\.,!?~·]+", "", text)


def check_emergency(text: str) -> EmergencyRule | None:
    """응급 키워드가 있으면 그 규칙을, 없으면 None을 돌려줍니다.

    '안 먹었어요' 같은 부정문도 응급으로 잡을 수 있습니다.
    놓치는 것보다 한 번 더 병원을 권하는 쪽이 안전하다고 보고 그대로 둡니다.
    """
    norm = _normalize(text)
    for word in EMERGENCY_IGNORE:
        norm = norm.replace(word, "")
    for rule in EMERGENCY_RULES:
        if any(k in norm for k in rule.keywords):
            return rule
    return None


def extract_symptoms(text: str) -> list[str]:
    norm = _normalize(text)
    found = []
    for name, keys in SYMPTOM_KEYWORDS.items():
        if any(k in norm for k in keys) or (name == "구토" and _VOMIT_RE.search(text)):
            found.append(name)
    return found


def raise_level(level: str) -> str:
    i = LEVELS.index(level)
    return LEVELS[min(i + 1, len(LEVELS) - 1)]


def apply_repeat_rule(
    level: str,
    symptoms: list[str],
    recent: list[tuple[datetime, list[str]]],
    now: datetime,
) -> tuple[str, str | None]:
    """최근 3일 기록에 같은 증상이 이번 것을 포함해 3번 이상이면 한 단계 올립니다.

    recent: (기록 시각, 증상 목록) 리스트. 이번 상담은 아직 저장 전이라 포함하지 않습니다.
    돌려주는 값: (최종 응급도, 판정 이유 문장 또는 None)
    """
    since = now - REPEAT_WINDOW
    for symptom in symptoms:
        count = 1 + sum(1 for at, syms in recent if at >= since and symptom in syms)
        if count >= REPEAT_THRESHOLD:
            new_level = raise_level(level)
            if new_level == level:
                return level, f"반복 규칙: 최근 3일 동안 {symptom} {count}번"
            return new_level, (
                f"반복 규칙: 최근 3일 동안 {symptom} {count}번이라 "
                f"응급도를 {level}에서 {new_level}(으)로 올렸습니다."
            )
    return level, None
